#pragma once
#include "../lexer-token/schedule.cuh"

namespace iterator_backend {
using namespace token;

// DefIds are meaningful only after the pinned core identity check.
enum CoreItem : U {
    FromFn=10859, Iterator=11307, IndexStr=40958, RangeFrom=41017,
    FromFnType=43409, Option=44817
};

struct Schema {
    Context w;

    MIR_HD bool tokenType(Type t) const {
        return t.tag==11 && !t.crate && t.def==w.meta->record.token && !t.count;
    }
    MIR_HD bool option(Type t) const {
        Types types{w.q};
        return types.core(t,Option) && t.count==1 && tokenType(types.arg(t,0));
    }
    // Use the original resolved binder rather than the erased type table.
    // Opaque bounds are HIR parent edges, separate from expression operands.
    MIR_HD bool signature(U b) const {
        auto q=w.q;
        auto f=q.body(b);
        Declarations check{q};
        if (!q.kind(f.item,"Item") || !q.kind(q.node(f.item).parent,"Crate") ||
            !check.signature(f,1,1)) return false;
        U binder=q.node(q.child(f.item,3)).aux, result=q.child(f.item,2);
        if (!check.string(q.child(f.item,1),binder) || !q.op(result,"OpaqueDef")) return false;
        auto range=ownerRange(q,b);
        U opaque=0, trait=0, bound=0, item=0, ty=0;
        for (U j=0; j<range.size; ++j) {
            U i=range.base+j;
            auto n=q.node(i);
            if (n.parent==result && q.kind(i,"OpaqueTy")) {
                if (opaque) return false;
                opaque=i;
            } else if (opaque && n.parent==opaque) {
                if (q.kind(i,"Lifetime") && n.aux==binder && !bound) bound=i;
                else if (q.kind(i,"TraitRef") && !trait && n.resolution==1 &&
                         n.crate==2 && n.def==Iterator) trait=i;
                else return false;
            }
        }
        // Constraints and their type nodes can precede their parents.
        for (U j=0; j<range.size; ++j) {
            U i=range.base+j;
            if (q.node(i).parent==trait && q.kind(i,"AssocItemConstraint")) {
                if (item || !equal(q.text(q.node(i).name),"Item")) return false;
                item=i;
            }
        }
        for (U j=0; j<range.size; ++j) {
            U i=range.base+j;
            if (q.node(i).parent==item && q.kind(i,"Ty")) {
                if (ty || !check.path(i,w.meta->record.token)) return false;
                ty=i;
            }
        }
        return opaque && trait && bound && item && ty;
    }
    MIR_HD bool closure(Body root, Body cb) const {
        auto q=w.q;
        Types t{q};
        auto ctor=w.type(root.value), closure=w.type(cb.item);
        auto kind=t.arg(closure,0), sig=t.arg(closure,1), fields=t.arg(closure,2);
        auto args=t.arg(sig,0);
        // rustc_middle::ty::Ty::to_opt_closure_kind represents FnMut as i16.
        if (cb.params || cb.root!=root.def || cb.parent!=root.def || q.args(cb.item).b!=2 ||
            !t.core(ctor,FromFnType) || ctor.count!=1 ||
            q.param(ctor.first)[1]!=q.site(cb.item).type ||
            closure.tag!=13 || closure.crate || closure.def!=cb.def || closure.count!=3 ||
            kind.tag!=3 || kind.aux!=2 || sig.tag!=14 || sig.count!=2 ||
            args.tag!=8 || args.count || !option(t.arg(sig,1)) || !option(w.type(cb.value)) ||
            fields.tag!=8 || fields.count!=1 || !t.string(t.arg(fields,0))) return false;
        auto &x=w.m.code[middle(cb.item)];
        if (x.op!=Closure || x.def!=cb.def || x.count!=1 || x.first>=q.l.captures) return false;
        auto c=q.capture(x.first);
        U input=q.child(root.item,0);
        if (c.closure!=cb.def || c.slot || c.base!=input || c.use!=4 || c.mut!=1 || c.count ||
            c.root!=q.site(input).type || c.place!=c.root || c.stored!=c.root ||
            !t.string(w.type(input)) || !q.op(input,"Binding") || q.args(input).a!=2) return false;
        w.meta->capture=input;
        return true;
    }
    MIR_HD void discover(bool all, bool missing, const Delivery &pin) const {
        w.validate(pin);
        if (w.out->error) return;
        U b=w.named("tokenize");
        if (b==None) { w.fail(404); return; }
        auto f=w.q.body(b);
        auto &deps=w.index[b];
        if (!signature(b) || deps.calls!=1) { w.fail(95,f.item,f.def); return; }
        U cb=deps.local[0].target;
        if (cb==None) { w.fail(404,f.item,f.def); return; }
        if (!closure(f,w.q.body(cb))) { w.fail(95,f.item,f.def); return; }
        w.meta->callback=cb;
        w.discover(b,all,missing,cb);
        if (!w.out->error && (!w.plan->live[cb] || !w.plan->live[w.named("first_token")]))
            w.fail(404,f.item,f.def);
    }
};
} // namespace iterator_backend
