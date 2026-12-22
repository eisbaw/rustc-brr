#pragma once
#include "lower.cuh"
#ifdef GPU_MIR_SPECIALIZE
#include "../lexer-specialization/select.cuh"
#endif

namespace runtime_mir {
struct Block {
    const Builder &e;
    U b,pc;
    const Instruction &x;
    const Slot &s;
    const BodyMap &g;
    Image q;
    Buffer out;
    U error;

    MIR_HD void header(U op,U dst,U next,U other=0,U unwind=0) {
#ifdef GPU_INLINE_MIR
        if (e.direct && op==Invoke) {
            // The input Resume still exists, but its block must be gone.
            if (unwind) error=433;
#ifdef GPU_MIR_SPECIALIZE
            op=specialize::Calls{e.w,x}.select();
#else
            op=InvokeContinue;
#endif
        }
#endif
        out.put(op); out.put(x.site); out.put(dst);
        out.put(next); out.put(other); out.put(unwind);
        if (dst>=g.locals || next>g.blocks || other>g.blocks || unwind>g.blocks)
            error=411;
    }
    MIR_HD void arg(U pos,U mode=Auto,U ty=0) {
        PlaceExpr p{};
        if (!p.resolve(e,pos,x.body) || p.local>=g.locals) { error=412; return; }
        if (mode) p.mode=mode;
        if (ty) p.type=ty;
        if (!p.n && p.type!=g.decl[p.local].type) { error=413; return; }
        p.write(out,e.w.m.code[pos].site);
    }
    MIR_HD void value(U site,U mode=Auto) {
        arg(Event::operand(e.w,site),mode);
    }
    MIR_HD U argument(U j) const { return q.p[q.l.edge+x.first+j]; }
    MIR_HD U referent(U ty) const {
        auto t=q.type(ty);
        return t.tag==9 && t.count==2 ? q.param(t.first+1)[1] : 0;
    }

    // A closure stores captures in declaration order. Retain the parent
    // generic prefix, closure-kind, signature and concrete environment.
    MIR_HD void closure() {
        auto ty=q.type(x.type);
        U body=e.w.find(x.def);
        if (ty.tag!=13 || ty.def!=x.def || ty.count<3 || body==None ||
            q.body(body).item!=x.site || q.body(body).parent!=x.body ||
            q.body(body).root!=x.body || e.rows[body].kind!=instances::ClosureBody) {
            error=414; return;
        }
        auto env=q.type(q.param(ty.first+ty.count-1)[1]);
        if (env.tag!=8 || env.count!=x.count) { error=415; return; }
        out.put(x.def); out.param(q,ty.first,ty.count);
        out.put(x.count);
        for (U j=0;j<x.count;++j) {
            auto c=q.capture(x.first+j);
            U local=e.slots[end(c.base)].binding;
            if (c.slot!=j || c.closure!=x.def || c.count || !local || local>=g.locals ||
                c.root!=c.place || g.decl[local].type!=c.root ||
                q.param(env.first+j)[1]!=c.stored) { error=416; return; }
            U mode=c.use==Shared ? SharedCapture : c.use==Mutable ? MutCapture :
                   c.use==4 ? ReadMove : Auto;
            if (!mode || (mode==ReadMove ? c.stored : referent(c.stored))!=c.place) {
                error=417; return;
            }
            PlaceExpr{c.place,local,mode,0,{}}.write(out,c.base);
        }
        out.put(x.count);
        for (U j=0;j<x.count;++j) {
            auto c=q.capture(x.first+j);
            out.put(c.closure); out.put(c.slot); out.put(c.base); out.put(c.use);
            out.put(c.root); out.put(c.place); out.put(c.stored); out.put(c.mut);
        }
    }

    // Construct the tuple *before* FnMut::call_mut. The tuple has its
    // own runtime place, so the signature and the move operands agree.
    MIR_HD void pack() {
        auto ty=q.type(g.decl[s.packed].type);
        header(Construct,s.packed,s.block+1);
        out.put(0); out.put(0); out.put(0); out.param(q,ty.first,ty.count);
        out.put(ty.count);
        for (U j=0;j<ty.count;++j) {
            U site=argument(j+1);
            if (q.param(ty.first+j)[1]!=q.site(site).result) { error=418; return; }
            value(site);
        }
    }

    MIR_HD void application() {
        U ty=0;
        auto params=q.site(x.site);
        if (x.first==q.args(x.site).first+1 && q.op(x.site,"Call")) {
            ty=q.site(q.child(x.site,0)).type;
            auto fn=q.type(ty);
            if (fn.tag!=12 || fn.def!=x.def || fn.crate!=x.crate) { error=419; return; }
            params.first=fn.first; params.count=fn.count;
        }
        if (x.op==Call && (!x.unwind || e.w.m.code[x.unwind].op!=Resume)) {
            error=420; return;
        }
        out.put(x.crate); out.put(x.def); out.put(x.op==Call ? ty : x.extra+1);
        out.param(q,params.first,params.count);
        if (s.packed) {
            out.put(2);
            value(argument(0));
            PlaceExpr{g.decl[s.packed].type,s.packed,ReadMove,0,{}}.write(out,x.site);
        } else {
            out.put(x.count);
            for (U i=0;i<x.count;++i) value(argument(i));
        }
    }

    MIR_HD void emit() {
        U op=action(q,x);
        if (s.packed) pack();
        U dst=x.op==Branch && !x.extra ? 0 : s.dst;
#ifdef GPU_ORIGINAL_LEXER_EXPORTS
        // Select the runtime MIR operation before publishing the final
        // device result. Neither intrinsic can unwind into its caller.
        if (op==Invoke && x.crate==2 && x.def==lexer_resolved::derive::Discriminant) {
            if (x.count!=1 || s.packed || !x.next || x.other) { error=429; return; }
            header(20,dst,e.edge(x.next));
            application(); // keep the type arguments as a check on the dereference
            return;
        }
        if (op==Invoke && x.crate==2 && x.def==lexer_resolved::derive::UnreachableFn) {
            if (x.count || s.packed) { error=430; return; }
            header(Impossible,0,0);
            out.put(0);
            return;
        }
        if (s.guard) {
            header(Invoke,dst,s.block+1+U(s.packed!=0),0,e.edge(x.unwind));
            application();
            header(21,0,e.edge(x.next)); // Goto after the normal return
            out.put(0);
            return;
        }
#endif
        header(op,dst,e.edge(x.next),e.edge(x.other),e.edge(x.unwind));
        switch (op) {
        case Bits: out.put(x.a); out.put(x.b); break;
        case Item: out.put(x.crate); out.put(x.def); out.put(x.extra+1); break;
        case Bytes: out.put(x.a); break;
        case Use:
            out.put(1);
            if (x.op==Bind) {
                // A failed guard can test the same scrutinee again. Binding
                // by value from a scalar or shared reference is a copy.
                auto ty=q.type(x.type);
                bool copy=ty.tag<=5 || (ty.tag==9 && !ty.aux);
                arg(begin(x.site),copy ? ReadCopy : ReadMove);
            } else value(x.a);
            return;
        case Reference: {
            U inner=referent(x.type);
            if (!inner || !x.b || x.b>TwoPhase) { error=421; return; }
            out.put(x.b); out.put(1);
            if (x.op==Bind) arg(begin(x.site),Inspect,inner);
            else arg(Event::previous(e.w,pc,x),Inspect);
            return;
        }
        case UnaryOp:
            out.put(x.extra); out.put(1); value(x.a); return;
        case BinaryOp:
            out.put(x.extra); out.put(2); value(x.a); value(x.b); return;
        case ConvertOp:
            out.put(x.op==Coerce ? x.b : 0); out.put(1);
            arg(Event::previous(e.w,pc,x)); return;
        case Construct: case Invoke: application(); return;
        case CaptureEnv: closure(); return;
        case Store: out.put(2); value(x.a,Write); value(x.b); return;
        case SwitchBool:
            out.put(q.kind(x.site,"Arm") ? x.site : 0);
            out.put(1); value(x.a); return;
        case SwitchVariant:
            out.put(x.crate); out.put(x.def); out.put(x.b+1);
            out.put(1); arg(begin(x.site),Inspect); return;
        case SwitchInt:
            out.put(x.b); out.put(x.extra); out.put(1); arg(begin(x.site),Inspect); return;
        case RetValue: out.put(1); value(x.a); return;
        case MakeUnit: case ContinueUnwind: case Impossible: break;
        default: error=422; return;
        }
        out.put(0);
    }
};
} // namespace runtime_mir
