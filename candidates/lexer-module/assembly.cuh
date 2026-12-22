#pragma once
#define LEXER_DERIVES_LIBRARY
#include "../lexer-derives/worker.cu"
#undef LEXER_DERIVES_LIBRARY
#include "../lexer-callbacks/schedule.cuh"
#include "analysis.cuh"
#include "unwind.cuh"

namespace lexer_module {
using namespace native;
using token::Context;

// Both selectors require nonzero Plan::live. Retain the selector identity
// there so the same queue and branch table also drive final publication.
enum Group : U { Unselected, Iterator, Escape };

MIR_HD inline bool identity(Context w, U b) {
    auto q=w.q;
    auto f=q.body(b);
    auto item=q.node(f.item);
    if (!f.def || item.owner!=f.root || q.node(f.value).owner!=f.root ||
        q.node(item.parent).owner!=f.parent) return false;
    for (U j=0; j<b; ++j) {
        auto other=q.body(j);
        if (other.def==f.def || other.item==f.item || other.value==f.value) return false;
    }
    if (f.def==f.root) {
        auto owner=ownerRange(q,b);
        return !item.local && owner.base==f.item && owner.parent==f.parent;
    }
    auto ty=w.type(f.item);
    auto &x=w.m.code[middle(f.item)];
    if (f.parent!=f.root || !q.op(f.item,"Closure") || item.aux!=f.def ||
        ty.tag!=13 || ty.crate || ty.def!=f.def || x.op!=Closure ||
        x.body!=f.parent || x.def!=f.def || x.first>q.l.captures || x.count>q.l.captures-x.first)
        return false;
    for (U i=0; i<x.count; ++i) {
        auto c=q.capture(x.first+i);
        if (c.closure!=f.def || c.slot!=i || c.base>=q.l.nodes || q.node(c.base).owner!=f.root ||
            !q.op(c.base,"Binding") || c.root!=q.site(c.base).type || c.place!=c.root || c.count)
            return false;
    }
    return true;
}

// Check edges against the declaration, projected type and owner role.
// A valid body number alone cannot justify switching calling conventions.
MIR_HD inline bool dependency(Context w, U b, parallel::Dependency edge) {
    auto q=w.q;
    U target=edge.target;
    if (target>=q.l.bodies || w.plan->live[b]!=w.plan->live[target]) return false;
    auto &x=w.m.code[middle(edge.site)];
    auto fn=q.body(target);
    if (x.body!=q.body(b).def) return false;
    if (x.op==Closure) return fn.item==edge.site && fn.def==x.def && fn.parent==x.body;
    if (x.op!=Call || fn.root!=fn.def) return false;
    if (x.crate==2 && x.def==callbacks::Map) {
        auto item=q.node(x.b);
        return !item.crate && item.resolution==1 && item.def==fn.def && fn.params==1;
    }
    if (x.crate || x.def!=fn.def || x.count!=fn.params || !q.args(x.site).count) return false;
    U callee=q.child(x.site,0);
    if (q.op(x.site,"MethodCall"))
        return equal(q.text(q.node(callee).name),q.text(q.node(fn.item).name));
    auto ty=w.type(callee);
    auto node=q.node(callee);
    return ty.tag==12 && !ty.crate && ty.def==fn.def &&
        (node.resolution!=1 || (!node.crate && node.def==fn.def));
}

// Private status for rustc's unnumbered lifetime diagnostic. A moved
// capture keeps the input reference's binder inside the returned closure.
// Erasing it from the expression types cannot satisfy a static bound.
constexpr U Outlives=10001;
MIR_HD inline U escape(Context w,U b) {
    auto q=w.q;
    auto f=q.body(b);
    if (f.root!=f.def || f.params!=1 || !q.kind(f.item,"Item") ||
        q.args(f.item).count<4) return 0;
    U binder=q.node(q.child(f.item,3)).aux, result=q.child(f.item,2);
    if (binder==None || !q.op(result,"OpaqueDef") ||
        !token::Declarations{q}.string(q.child(f.item,1),binder)) return 0;
    auto range=ownerRange(q,b);
    bool required=false;
    for (U i=range.base;i<range.base+range.size;++i) {
        auto n=q.node(i);
        if (q.kind(i,"Lifetime") && q.kind(n.parent,"OpaqueTy") &&
            q.node(n.parent).parent==result && equal(q.text(n.name),"'static")) required=true;
    }
    auto ret=w.type(f.value);
    if (!required || ret.count!=1 || !Types{q}.core(ret,iterator_backend::FromFnType)) return 0;
    for (U i=0;i<q.l.bodies;++i) {
        auto cb=q.body(i);
        if (cb.parent!=f.def || cb.root!=f.def || q.param(ret.first)[1]!=q.site(cb.item).type) continue;
        auto &x=w.m.code[middle(cb.item)];
        if (x.op!=Closure || x.first>=q.l.captures || x.count!=1) continue;
        auto c=q.capture(x.first);
        if (c.base==q.child(f.item,0) && c.use==4 && c.closure==cb.def && c.stored==c.root)
            return q.node(cb.item).parent;
    }
    return 0;
}

struct Backend : iterator_backend::IteratorBackend {
    MIR_HD static void discover(Context w, bool, bool missing, const token::Delivery &pin) {
        // Every invocation covers the full module, including --all. Neither
        // graph may discover a new root by silently accepting orphan bodies.
#ifdef __CUDA_ARCH__
        __shared__ batch::Requests scratch;
        U lane=threadIdx.x, stride=blockDim.x;
#else
        batch::Requests scratch;
        U lane=0, stride=1;
#endif
        for (U b=lane; b<w.q.l.bodies; b+=stride) {
            auto &r=w.reach[b];
            if (!r.error && !identity(w,b)) { r.error=95; r.site=w.q.body(b).item; }
        }
        batch::sync();
        if (!lane) {
            U b=w.named("tokenize");
            if (b!=None && !w.reach[b].error) {
                if (U site=escape(w,b)) w.fail(Outlives,site,w.q.body(b).def);
            }
        }
        batch::sync();
        if (w.out->error) return;
        batch::validate(w,scratch,pin,lane,stride);
        batch::sync();
        if (!lane && !w.out->error) {
            U first=w.plan->requested;
            callbacks::discover(w,false,missing);
            for (U i=first; i<w.plan->requested; ++i)
                w.plan->live[w.plan->index[i]]=Escape;
        }
        batch::sync();
        if (w.out->error) return;
        // Validate independently per caller. Reduce in body order so a
        // rejected module has the same diagnostic on both schedules.
        for (U b=lane; b<w.q.l.bodies; b+=stride) {
            auto &r=w.reach[b];
            if (r.error || !w.plan->live[b]) continue;
            auto &idx=w.index[b];
            for (U j=0; j<idx.calls; ++j) {
                if (!dependency(w,b,idx.local[j])) { r.error=95; r.site=idx.local[j].site; break; }
            }
        }
        batch::sync();
        if (!lane) for (U b=0;b<w.q.l.bodies;++b) {
            auto &r=w.reach[b];
            if (r.error) { w.fail(r.error,r.site,w.q.body(b).def); return; }
        }
    }
    MIR_HD static void lower(Context w, U b, U pc) {
        // This schedule has already checked conflicting Chars borrows
        // on the graph. The standalone selector still uses lexical order.
        auto &x=w.m.code[pc];
        if (w.plan->live[b]==Escape && x.op==Borrow && x.a!=x.dst &&
            Types{w.q}.core(w.type(x.a),callbacks::CharIter)) {
            auto &f=w.fragments[pc];
            auto &p=w.m.code[middle(x.a)];
            callbacks::Select emitter{{w,b,f}};
            f.count=f.links=f.failure=0;
            if (p.op==Place) { emitter.address(9,p.a); emitter.imm(10,0); }
            else if (p.op==Deref) emitter.pair(9,x.a);
            else { f.failure=95; return; }
            emitter.store(x.dst);
            emitter.jump(x.next);
        } else if (w.plan->live[b]==Escape) callbacks::selectPC(w,pc);
        else iterator_backend::IteratorBackend::lower(w,b,pc);
    }
    MIR_HD static void encode(Context w, U b, U lane) {
        if (w.plan->live[b]==Escape) callbacks::emitBody(w,b,lane);
        else iterator_backend::IteratorBackend::encode(w,b,lane);
    }
};

MIR_HD inline void validate(Context w, U pc) {
    if (pc>=w.m.slots || w.out->error || !w.seen[pc]) return;
    U b=w.seen[pc]-1;
    if (!w.plan->live[b]) return;
    auto &f=w.fragments[pc];
    if (f.failure) return;
    auto &x=w.m.code[pc];
    U adr=0;
    if (w.plan->live[b]==Escape && callbacks::adapter(w.q,x)) {
        U target=w.find(x.def);
        if (target==None || w.plan->live[target]!=Escape) { f.failure=404; return; }
        adr=w.m.slots+target;
    }
    if (!derives::edges(w,pc,f,adr)) f.failure=90;
}

// Each owner must have exactly one consumer. The sentinel and two
// Eq obligations are checked but never become native functions.
MIR_HD inline void assemble(Context w, derives::Code *code) {
    for (U b=0; b<w.q.l.bodies && !w.out->error; ++b) {
        auto body=w.q.body(b);
        auto &c=code[b];
        if (c.error) { w.fail(c.error,body.item,body.def); break; }
        U consumers=U(w.plan->live[b]!=Unselected)+U(body.def==w.meta->constant)+U(c.method!=0);
        if (consumers!=1 || (c.method && c.def!=body.def))
            w.fail(95,body.item,body.def);
    }
    derives::assemble(w,code);
    if (w.out->error) return;
    for (U b=0; b<w.q.l.bodies; ++b) {
        auto &c=code[b];
        if (w.plan->live[b]) continue;
        auto &r=w.reach[b];
        r.base=c.n ? c.base : 0;
        r.words=c.n;
        r.frame=c.n && c.words[0]==0xa9be53f3 ? 32 : 0;
    }
    module_checks::unwind(w);
}
} // namespace lexer_module
