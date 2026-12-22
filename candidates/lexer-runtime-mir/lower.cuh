#pragma once
#define LEXER_INSTANCES_LIBRARY
#include "../lexer-instances/worker.cu"
#undef LEXER_INSTANCES_LIBRARY
#include "../lexer-places/places.cuh"

namespace runtime_mir {
using namespace native;
using instances::Buffer;
using places::Event;
constexpr U Format=0x314d524c; // LRM1
enum Role : U { Result, Argument, Environment, BindingLocal, Temp, Merged };
enum Action : U {
    Project, Use, Bits, Item, Bytes, Reference, UnaryOp, BinaryOp, ConvertOp,
    Construct, CaptureEnv, Store, Invoke, SwitchBool, SwitchVariant, SwitchInt,
    RetValue, ContinueUnwind, Impossible, MakeUnit
};
enum Access : U { Auto, ReadCopy, ReadMove, Inspect, Write, SharedCapture, MutCapture };
#ifdef GPU_INLINE_MIR
constexpr U InvokeContinue=22;
#endif

struct Decl { U role, site, type; };
struct Slot {
    U block, dst, binding, packed;
#ifdef GPU_ORIGINAL_LEXER_EXPORTS
    U guard;
#endif
};
struct BodyMap {
    static constexpr U Limit=512, Literals=128;
    U error,site,locals,blocks,header,strings;
#ifdef GPU_PARAM_ATTRS
    U attributes;
#endif
    U keys[Literals];
    Decl decl[Limit];

    MIR_HD void fail(U code,U at) {
        if (!error) { error=code; site=at; }
    }
    MIR_HD U add(U role,U at,U ty) {
        if (!ty || locals==Limit) { fail(401,at); return 0; }
        decl[locals]={role,at,ty};
        return locals++;
    }
    MIR_HD void prefix(Buffer &out) const {
        out.put(locals); out.put(blocks);
        for (U j=0;j<locals;++j) {
            auto d=decl[j];
            out.put(d.role); out.put(d.site); out.put(d.type);
        }
    }
};

MIR_HD inline bool tupleCall(const Instruction &x) {
    return x.op==Call && x.crate==2 && x.def==callbacks::CallMut;
}
MIR_HD inline U action(Image q,const Instruction &x) {
    switch (x.op) {
    case Jump: case ScopeEnd: case Input: case Declare:
    case Place: case Copy: case Move: case Upvar: case PatternPlace:
    case Field: case Deref: return Project;
    case Bind: return x.b ? Reference : Use;
    case Join: return Use;
    case Literal: return q.op(x.site,"Let") ? Project : Bits;
    case Constant: return Item;
    case String: return Bytes;
    case Borrow: return Reference;
    case Unary: return UnaryOp;
    case Binary: return BinaryOp;
    case Cast: case Coerce: return ConvertOp;
    case Aggregate: return Construct;
    case Closure: return CaptureEnv;
    case Assign: return Store;
    case Call: return Invoke;
    case Branch: return q.op(x.a,"Let") ? Project : SwitchBool;
    case TestVariant: return SwitchVariant;
    case TestLiteral: return SwitchInt;
    case Return: return RetValue;
    case Resume: return ContinueUnwind;
    case Unreachable: return Impossible;
    // A non-unit if/else writes its result at each arm's join.
    case Unit: return q.op(x.site,"If") && q.args(x.site).count==3 ? Project : MakeUnit;
    default: return None;
    }
}

struct Builder : instances::Export {
    BodyMap *bodies;
    Slot *slots;
#ifdef GPU_INLINE_MIR
    bool direct=true;
#endif

    MIR_HD U edge(U pc) const {
        for (U j=0;pc && j<MaxPCs;++j) {
#ifdef GPU_LEXER_DATAFLOW
            if (pc>=w.m.slots) return None;
#endif
            if (slots[pc].block) return slots[pc].block;
            const auto &x=w.m.code[pc];
            // let Some(v) = next() in a condition. Failure goes directly
            // to the else arm. Success reaches the then arm via Bind.
            // Keeping the two synthetic bool assignments and a later
            // SwitchBool would merge a path where v is uninitialized.
            if (x.op==Literal && w.q.op(x.site,"Let") && pc==middle(x.site)) {
                const auto &branch=w.m.code[middle(w.q.node(x.site).parent)];
                if (branch.op!=Branch || branch.a!=x.site) return None;
                pc=branch.other;
            } else pc=x.next;
        }
        return pc ? None : 0;
    }

    // Parameters precede numbered temporaries on either schedule.
    MIR_HD void declareArguments(U b) const {
        if (w.out->error) return;
        auto q=w.q;
        auto f=q.body(b);
        auto &g=bodies[b];
        auto &row=rows[b];
        g.error=g.site=g.locals=g.blocks=g.header=g.strings=0;
        row={f.def,f.parent,f.root,kind(b),0,0,0,0};
        if (!row.kind || row.kind==instances::Scalar) return;
        g.add(Result,f.value,q.site(f.value).result);
        if (row.kind==instances::ClosureBody) {
            auto ty=q.site(f.item).type;
            if (!ty || q.type(ty).tag!=13 || q.type(ty).def!=f.def ||
                f.parent!=f.root || !q.op(f.item,"Closure")) { g.fail(402,f.item); return; }
            // The interned placeholder type is the closure. Environment
            // declares a receiver of type &mut Self with an erased lifetime.
            g.add(Environment,f.item,ty);
        }
        for (U i=0;i<f.params;++i) {
            U site=paramSite(q,f,i);
            const auto &param=w.m.code[begin(site)];
            if (param.op!=Input || param.a!=i) { g.fail(403,site); return; }
            slots[begin(site)].dst=g.add(Argument,site,param.type);
        }
        row.arguments=g.locals-1;
    }

    // One writer per owner. The PC table is scratch only. After this pass
    // references to places, arguments and successors are dense local indices.
    MIR_HD void declare(U b) const {
        declareArguments(b);
        auto &row=rows[b];
        auto &g=bodies[b];
        if (w.out->error || g.error || !row.kind || row.kind==instances::Scalar) return;
        auto q=w.q;
        auto f=q.body(b);
        auto &r=w.reach[b];
        for (U j=0;j<r.count && !g.error;++j) {
            U pc=r.pcs[j];
            const auto &x=w.m.code[pc];
            auto &s=slots[pc];
            U op=action(q,x);
            if (op==None) { g.fail(404,x.site); return; }
            if (op==Bytes) {
                if (g.strings==BodyMap::Literals) { g.fail(90,x.site); return; }
                g.keys[g.strings++]=x.a;
            }
            if (x.op==Declare || x.op==Bind) {
                U site=x.op==Bind ? x.dst : x.site;
                U &id=slots[end(site)].binding;
                if (!id) id=g.add(BindingLocal,site,x.type);
                if (g.decl[id].type!=x.type) g.fail(405,x.site);
                if (x.op==Bind) s.dst=id;
            }
            if (op==Project) continue;
            s.block=++g.blocks;
            if (tupleCall(x)) {
                auto subst=q.site(x.site);
                if (subst.count!=2) { g.fail(406,x.site); return; }
                U pack=q.param(subst.first+1)[1];
                if (!pack || q.type(pack).tag!=8 || q.type(pack).count+1!=x.count) {
                    g.fail(407,x.site); return;
                }
                s.packed=g.add(Temp,x.site,pack);
                ++g.blocks;
            }
            if (x.op==Bind || (op>=SwitchVariant && op<=Impossible)) continue;
            if (x.op==Branch && !x.extra) continue;
            if (x.op==Join || x.op==Unit || x.op==Branch) {
                // Both arms target the same place. A lazy binary operation
                // writes its known short-circuit value on its bypass edge.
                auto &target=slots[middle(x.dst)].dst;
                if (!target) target=g.add(Merged,x.dst,x.type);
                if (g.decl[target].type!=x.type) g.fail(408,x.site);
                s.dst=target;
            } else {
                // Index::index returns a reference. LIR names the resulting
                // *place*; insert the dereference when consumed instead.
                U ty=x.type;
                if (x.op==Call && x.flags==IndexResult) {
                    ty=q.site(x.a).result;
                    if (!ty || q.type(ty).tag!=9 || q.type(ty).count!=2 ||
                        q.param(q.type(ty).first+1)[1]!=x.type) { g.fail(409,x.site); return; }
                }
                s.dst=g.add(Temp,x.site,ty);
            }
        }
#ifdef GPU_ORIGINAL_LEXER_EXPORTS
        // Count incoming edges before renumbering. A call with a cleanup
        // needs a private normal successor if its destination is shared.
        // Packed FnMut tuples already have a single private edge to the call.
        if (g.error || g.blocks>MaxPCs) { g.fail(431,f.item); return; }
        unsigned char predecessors[MaxPCs+1];
        for (U i=0;i<=g.blocks;++i) predecessors[i]=0;
        for (U i=0;i<r.count;++i) {
            U pc=r.pcs[i];
            if (!slots[pc].block) continue;
            const auto &x=w.m.code[pc];
            if (x.op==Call && x.crate==2 && x.def==lexer_resolved::derive::UnreachableFn) continue;
            U targets[]={edge(x.next),edge(x.other)};
            for (U target:targets) {
                if (target>g.blocks) { g.fail(431,x.site); return; }
                if (target && predecessors[target]<2) ++predecessors[target];
            }
        }
        for (U i=0;i<r.count;++i) {
            U pc=r.pcs[i];
            const auto &x=w.m.code[pc];
            if (x.op!=Call || !slots[pc].block || !x.unwind) continue;
            if (x.crate==2 && (x.def==lexer_resolved::derive::Discriminant ||
                              x.def==lexer_resolved::derive::UnreachableFn)) continue;
            slots[pc].guard=predecessors[edge(x.next)]>1;
        }
        U extra=0;
        for (U i=0;i<r.count;++i) {
            auto &s=slots[r.pcs[i]];
            if (!s.block) continue;
            s.block+=extra;
            extra+=s.guard;
        }
        g.blocks+=extra;
        if (g.blocks>MaxPCs) { g.fail(431,f.item); return; }
#endif
        finishDeclaration(b);
    }

    MIR_HD void finishDeclaration(U b) const {
        auto &row=rows[b];
        auto &g=bodies[b];
        auto f=w.q.body(b);
        row.entry=edge(w.m.fn[b].entry);
        if (!row.entry || row.entry>g.blocks) g.fail(410,f.item);
        Buffer header{nullptr,0,0};
        g.prefix(header);
        g.header=header.size;
    }

#ifdef GPU_INLINE_MIR
    // LIR reserves one terminal cleanup PC per owner. Only a bare Resume
    // reached exclusively from unwind edges can become UnwindAction::Continue.
    // Keep the input graph immutable for operand resolution in runtimeBlocks.
    MIR_HD void inlineCleanup(U b,U lane,U stride) const {
        auto &g=bodies[b];
        auto &row=rows[b];
        if (w.out->error || g.error || !row.kind || row.kind==instances::Scalar) return;
        const auto &r=w.reach[b];
        const auto &fn=w.m.fn[b];
        U pc=w.m.resume(b);
        const auto &resume=w.m.code[pc];
        U removed=slots[pc].block;
        bool bad=pc!=fn.cleanup || resume.op!=Resume || resume.body!=fn.def ||
            resume.site!=w.q.body(b).value || resume.next || resume.other || resume.unwind ||
            resume.dst || resume.type || resume.a || resume.b || resume.extra ||
            resume.crate || resume.def || resume.flags || resume.first || resume.count ||
            removed>g.blocks || removed==row.entry;
        bool called=false;
        for (U i=lane;i<r.count;i+=stride) {
            U source=r.pcs[i];
            const auto &x=w.m.code[source];
            bad|=x.body!=fn.def || x.next==pc || x.other==pc ||
                 (x.op==Resume && source!=pc);
            if (x.op==Call) {
                bad|=x.unwind!=pc;
                called=true;
            } else bad|=x.unwind!=0;
        }
#ifdef __CUDA_ARCH__
        called=__syncthreads_or(called);
        bad=__syncthreads_or(bad);
#endif
        if (bad || called!=(removed!=0)) {
            if (!lane) g.fail(432,resume.site);
            return;
        }
        if (!removed) return;
        // All lanes have read the old block number before any slot changes.
        // Packed tuples and guarded returns keep their relative offsets.
        for (U i=lane;i<r.count;i+=stride) {
            U &block=slots[r.pcs[i]].block;
            if (block==removed) block=0;
            else if (block>removed) --block;
        }
        if (!lane) {
            --g.blocks;
            if (row.entry>removed) --row.entry;
            Buffer header{nullptr,0,0};
            g.prefix(header);
            g.header=header.size;
        }
    }
#endif
};

// The projection stack is built inward and serialized outward. Downcasts
// are consumed only when a field is selected after a variant test.
struct PlaceExpr {
    U type,local,mode,n;
    struct Step { U kind,index,aux; } steps[12];

    MIR_HD void push(U kind,U index=0,U aux=0) {
        if (n<12) steps[n]={kind,index,aux};
        ++n;
    }
    MIR_HD bool resolve(const Builder &e,U pc,U owner) {
        auto w=e.w;
        type=w.m.code[pc].type;
        mode=ReadMove;
        for (U depth=0;depth<32;++depth) {
            const auto &y=w.m.code[pc];
            if (y.body!=owner || n>12) return false;
            U how=y.op==Field || y.op==Upvar || y.op==Deref ? y.flags : y.op;
            if (!depth && how==Copy) mode=ReadCopy;
            switch (y.op) {
            case Place: case Copy: case Move: case Declare:
                local=e.slots[end(y.op==Declare ? y.site : y.a)].binding;
                break;
            case Upvar:
                local=1;
                if (y.extra==Shared || y.extra==Mutable) push(places::DerefStep);
                push(places::CaptureStep,y.b,owner);
                push(places::DerefStep);
                break;
            case PatternPlace: {
                const auto &test=w.m.code[middle(y.site)];
                if (test.op==TestVariant && n && steps[n-1].kind==places::MemberStep)
                    push(places::VariantStep,test.def,test.crate);
                if (y.extra>8) return false;
                for (U i=0;i<y.extra;++i) push(places::DerefStep);
                if (y.b!=None) push(places::MemberStep,y.b);
                pc=Event::operand(w,y.a);
                continue;
            }
            case Field:
                push(places::MemberStep,y.b);
                pc=Event::operand(w,y.a);
                continue;
            case Deref:
                push(places::DerefStep);
                pc=Event::previous(w,pc,y);
                continue;
            case Call:
                if (y.flags==IndexResult) push(places::DerefStep);
                [[fallthrough]];
            default:
                local=e.slots[pc].dst;
                break;
            }
            return local && type && n<=12;
        }
        return false;
    }

    MIR_HD void write(Buffer &out,U site) const {
        out.put(mode); out.put(site); out.put(type); out.put(local); out.put(n);
        for (U j=n;j;--j) {
            auto p=steps[j-1];
            out.put(p.kind); out.put(p.index); out.put(p.aux);
        }
    }
};
} // namespace runtime_mir
