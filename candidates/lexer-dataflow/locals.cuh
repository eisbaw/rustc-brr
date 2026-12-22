#pragma once
#include "work.cuh"

namespace dataflow {
using namespace runtime_mir;

// A merged value or repeated binding has a single allocation site. Elect
// its earliest BFS position before scanning. This is the same order used
// by runtime_mir::Builder::declare, including packed callback arguments.
struct Place {
    U *index;
    U role, site;
};
__device__ inline Place place(const Runtime &e,const Instruction &x,U op,U rank) {
    if (x.op==Declare || x.op==Bind) {
        U i=x.op==Bind ? x.dst : x.site;
        return {&e.slots[end(i)].binding,BindingLocal,i};
    }
    if (op==Project || (op>=SwitchVariant && op<=Impossible) ||
        (x.op==Branch && !x.extra)) return {};
    if (x.op==Join || x.op==Unit || x.op==Branch) {
        // A short-circuit branch can write an ancestor's destination
        // into its own slot. A later join must inherit that destination.
        // Look up each definition as of the referencing instruction.
        // Strictly decreasing BFS ranks bound even a cyclic input.
        U site=x.dst;
        while (true) {
            U pc=middle(site);
            U writer=e.slots[pc].guard;
            if (!writer || writer>rank) return {&e.slots[pc].dst,Merged,site};
            site=e.w.m.code[pc].dst;
            rank=writer-1;
        }
    }
    return {nullptr,Temp,x.site};
}

// Failure reduction retains the serial first failing PC in every tile.
__device__ inline bool failed(BodyMap &g,U code,U site) {
    U mask=__ballot_sync(Full,code!=0);
    if (!mask) return false;
    U first=__ffs(mask)-1;
    U reason=__shfl_sync(Full,code,first);
    U at=__shfl_sync(Full,site,first);
    if (!threadIdx.x) g.fail(reason,at);
    return true;
}

__device__ inline bool declare(const Runtime &e,U b,U *pred,U fault,Workload &work,bool trace) {
    auto w=e.w;
    if (w.out->error) return false;
    U lane=threadIdx.x;
    auto q=w.q;
    auto f=q.body(b);
    auto &g=e.bodies[b];
    auto &r=w.reach[b];
    auto &row=e.rows[b];
    if (!lane) {
        Tick start=trace ? lir::now() : 0;
        e.declareArguments(b);
        if (trace) work.serial_ns=lir::now()-start;
    }
    __syncwarp();
    if (g.error || !row.kind || row.kind==instances::Scalar) return false;
    U count=r.count;
    work.serial=g.locals;
    work.parallel=count;
    // Guard bits have no value until the cleanup pass. Temporarily
    // use them to index redirected lazy-branch writes by BFS position.
    for (U i=lane;i<count;i+=Warp) {
        U pc=r.pcs[i];
        auto &x=w.m.code[pc];
        if (x.op==Branch && x.extra && x.dst!=x.site) e.slots[pc].guard=i+1;
    }
    __syncwarp();
    for (U i=lane;i<count;i+=Warp) {
        auto &x=w.m.code[r.pcs[i]];
        auto p=place(e,x,action(q,x),i);
        if (p.index) atomicMax(p.index,~i);
    }
    __syncwarp();

    U locals=g.locals,blocks=0,strings=0;
    for (U base=0;base<count;base+=Warp) {
        U i=base+lane;
        U pc=i<count ? r.pcs[i] : 0;
        auto &x=w.m.code[pc];
        U op=pc ? action(q,x) : U(Project);
        Place p=place(e,x,op,i);
        bool alloc=p.index ? *p.index==~i : p.role==Temp;
        bool pack=pc && tupleCall(x);
        bool string=op==Bytes;
        // A tile contributes at most 64 blocks, 64 locals, 32 strings.
        U sums=0;
        U before=prefix(U(alloc)+pack+((U(op!=Project)+pack)<<8)+(U(string)<<16),sums);
        U local=locals+(before&255), block=blocks+((before>>8)&255);
        U key=strings+(before>>16);
        U ty=x.type,tuple=0,error=0;
        if (op==None) error=404;
        else if (string && key>=BodyMap::Literals) error=90;
        else if (pack) {
            auto sub=q.site(x.site);
            if (sub.count!=2) error=406;
            else {
                tuple=q.param(sub.first+1)[1];
                if (!tuple || tuple>q.l.types || q.type(tuple).tag!=8 ||
                    q.type(tuple).count+1!=x.count) error=407;
            }
        } else if (x.op==Call && x.flags==IndexResult) {
            ty=q.site(x.a).result;
            if (!ty || ty>q.l.types || q.type(ty).tag!=9 || q.type(ty).count!=2 ||
                q.param(q.type(ty).first+1)[1]!=x.type) error=409;
        }
        if (!error && ((alloc && !ty) || local+pack+alloc>BodyMap::Limit)) error=401;
        if (failed(g,error,x.site)) return false;
        // Every reader of a winner rank must finish before conversion to
        // a dense local number. Later tiles only see committed indices.
        __syncwarp();
        if (pc) {
            auto &s=e.slots[pc];
            if (string) g.keys[key]=x.a;
            if (op!=Project) s.block=block+1;
            if (pack) {
                s.packed=local;
                g.decl[local++]={Temp,x.site,tuple};
            }
            if (alloc) {
                g.decl[local]={p.role,p.site,ty};
                if (p.index) *p.index=local;
                else s.dst=local;
            }
        }
        locals+=sums&255;
        blocks+=(sums>>8)&255;
        strings+=sums>>16;
        __syncwarp();
    }

    if (blocks>MaxPCs) {
        if (!lane) g.fail(431,f.item);
        return false;
    }
    // Resolve every read against the original elected indices before
    // alias writes can replace them. Reuse the predecessor scratch.
    for (U base=0;base<count;base+=Warp) {
        U i=base+lane,pc=i<count ? r.pcs[i] : 0;
        auto &x=w.m.code[pc];
        U error=0;
        if (pc) {
            pred[i]=0;
            auto p=place(e,x,action(q,x),i);
            if (p.index) {
                U id=*p.index;
                if (id>=locals || g.decl[id].type!=x.type)
                    error=p.role==Merged ? 408 : 405;
                else if (x.op!=Declare) pred[i]=id;
            }
        }
        if (failed(g,error,x.site)) return false;
    }
    __syncwarp();
    for (U i=lane;i<count;i+=Warp) {
        auto &slot=e.slots[r.pcs[i]];
        if (pred[i]) slot.dst=pred[i];
        slot.guard=0;
    }
    __syncwarp();
    for (U i=lane;i<=blocks;i+=Warp) pred[i]=0;
    __syncwarp();
    for (U base=0;base<count;base+=Warp) {
        U i=base+lane,pc=i<count ? r.pcs[i] : 0;
        auto &x=w.m.code[pc];
        U error=0;
        if (pc) {
            auto &s=e.slots[pc];
            if (s.block && !(x.op==Call && x.crate==2 &&
                x.def==lexer_resolved::derive::UnreachableFn)) {
                U targets[]={e.edge(fault==Late ? w.m.slots : x.next),e.edge(x.other)};
                for (U target:targets) {
                    if (target>blocks) error=431;
                    else if (target) atomicAdd(pred+target,1u);
                }
            }
        }
        if (failed(g,error,x.site)) return false;
    }
    __syncwarp();
    for (U i=lane;i<count;i+=Warp) {
        U pc=r.pcs[i];
        auto &x=w.m.code[pc];
        if (x.op!=Call || !e.slots[pc].block || !x.unwind) continue;
        if (x.crate==2 && (x.def==lexer_resolved::derive::Discriminant ||
                           x.def==lexer_resolved::derive::UnreachableFn)) continue;
        e.slots[pc].guard=pred[e.edge(x.next)]>1;
    }
    __syncwarp();
    U extra=0;
    for (U base=0;base<count;base+=Warp) {
        U i=base+lane,pc=i<count ? r.pcs[i] : 0;
        auto &s=e.slots[pc];
        U amount=prefix(pc ? s.guard : 0,extra);
        if (pc && s.block) s.block+=amount;
    }
    __syncwarp();
    if (!lane) {
        Tick start=trace ? lir::now() : 0;
        g.strings=strings;
        g.locals=locals;
        g.blocks=blocks+extra;
        if (g.blocks>MaxPCs) g.fail(431,f.item);
        else e.finishDeclaration(b);
        if (trace) work.serial_ns+=lir::now()-start;
    }
    return lane<count;
}
} // namespace dataflow
