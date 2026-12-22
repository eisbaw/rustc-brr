#pragma once
#include "../lexer-runtime-mir/lower.cuh"

namespace runtime_mir::specialize {
// The original call payload survives as a witness for the MIR importer.
// Only these concrete, non-unwinding implementations may lose the call.
enum Operation : U { StrLen=23, StrEmpty, ScalarCmp, ScalarEq, CharAscii };

struct Calls {
    const Work &w;
    const Instruction &x;

    MIR_HD U argumentType(U index) const {
        U site=w.q.p[w.q.l.edge+x.first+index];
        return w.m.code[Event::operand(w,site)].type;
    }
    MIR_HD U referent(U id) const {
        if (!id) return 0;
        auto t=w.q.type(id);
        if (t.tag!=9 || t.aux || t.count!=2) return 0;
        auto region=w.q.param(t.first), arg=w.q.param(t.first+1);
        return region[0]==2 && arg[0]==1 ? arg[1] : 0;
    }
    MIR_HD U primitive(U id) const {
        if (!id) return 0;
        auto t=w.q.type(id);
        return t.aux || t.crate || t.def || t.count ? 0 : t.tag;
    }
    MIR_HD bool substitution(U index,U expected) const {
        auto p=w.q.param(index);
        return p[0]==1 && p[1]==expected && !p[2];
    }

    MIR_HD U select() const {
        namespace core=lexer_resolved::derive;
        // The worker has validated the pinned core fingerprint before lowering.
        if (x.crate!=2 || x.flags || !x.next || x.other) return InvokeContinue;
        auto q=w.q;
        auto site=q.site(x.site);
        bool direct=x.first==q.args(x.site).first+1 && q.op(x.site,"Call");
        if (!direct && x.count==1 && !site.count) {
            U source=primitive(referent(argumentType(0))), result=primitive(x.type);
            if (x.def==native::Length && source==6 && result==4) return StrLen;
            if (x.def==callbacks::Empty && source==6 && result==1) return StrEmpty;
            if (x.def==native::Ascii && source==2 && result==1) return CharAscii;
        }
        if (x.count!=2 || (x.def!=core::Cmp && x.def!=core::EqualFn))
            return InvokeContinue;
        U lhs=referent(argumentType(0)), rhs=referent(argumentType(1));
        if (!lhs || lhs!=rhs) return InvokeContinue;
        if (x.def==core::Cmp && direct) {
            auto fn=Types{q}.get(q.site(q.child(x.site,0)).type);
            auto result=Types{q}.get(x.type);
            if (fn.tag!=12 || fn.crate!=2 || fn.def!=x.def || fn.count!=1 ||
                !substitution(fn.first,lhs) || !Types{q}.core(result,core::Ordering) ||
                result.count) return InvokeContinue;
            U tag=primitive(lhs);
            if (tag==1 || tag==3 || tag==4) return ScalarCmp;
        }
        if (x.def==core::EqualFn && !direct && site.count==2 && primitive(x.type)==1 &&
            substitution(site.first,lhs) && substitution(site.first+1,rhs)) {
            U tag=primitive(referent(lhs));
            if (tag==1 || tag==4) return ScalarEq;
        }
        return InvokeContinue;
    }
};
} // namespace runtime_mir::specialize
