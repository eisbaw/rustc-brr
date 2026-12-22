#pragma once
#include "../iterator-infer/check.cuh"
#include "../lexer-callbacks/select.cuh"

namespace lexer_resolved {
using namespace iterator_infer;

// A generic parameter belongs to its inference owner. The two callback
// signatures share F/#0 but differ in their constraining tuple.
enum Esc : U {
    Generic=EndTypes+64, MutGeneric, CaptureGeneric, SpanIndex, ByteResult,
    ByteLocated, CharArgs, ByteArgs, MaybeIndex, BytesIter, MutBytesIter,
    ByteArgs1, LastType
};
MIR_HD inline void loadEscapes(Syntax q) {
    q.define(Generic,15);
    q.define(MutGeneric,9,1,0,0,Erased,Generic);
    q.define(CaptureGeneric,9,1,0,0,Erased,MutGeneric);
    q.define(SpanIndex,11,0,2,callbacks::Span,Usize);
    q.define(ByteResult,11,0,2,callbacks::Result,U8,Error);
    q.define(ByteLocated,11,0,2,callbacks::Result,U8,OffsetError);
    q.define(CharArgs,8,0,0,0,SpanIndex,ResultChar);
    q.define(ByteArgs,8,0,0,0,SpanIndex,ByteResult);
    q.define(MaybeIndex,11,0,2,callbacks::Option,Usize);
    q.define(BytesIter,11,0,2,callbacks::ByteIter,Erased);
    q.define(MutBytesIter,9,1,0,0,Erased,BytesIter);
    q.define(ByteArgs1,8,0,0,0,U8);
}

struct EscEnv : Environment {
    MIR_HD U argument(U i,U j) const {
        for (U k=0;k<p[5];++k) {
            auto a=arguments()+3*k;
            if (node(a[0]).parent==i && a[2]==2 && !j--) return a[1];
        }
        return 0;
    }
    MIR_HD U output(U i) const {
        auto n=node(i);
        if (n.resolution==1 && n.crate==2) {
            if (n.def==callbacks::Option && leaf(argument(i,0))==Usize) return MaybeIndex;
            if (n.def==callbacks::Result && leaf(argument(i,0))==U8) {
                U error=argument(i,1);
                if (leaf(error)==Error) return ByteResult;
                if (op(error,"Tup") && args(error).count==2 && leaf(child(error,0))==Usize &&
                    leaf(child(error,1))==Error) return ByteLocated;
            }
        }
        return written(i);
    }
    MIR_HD bool corePath(U i,U def) const {
        auto n=node(i);
        return n.resolution==1 && n.crate==2 && n.def==def;
    }
    MIR_HD U bound(U b,U param) const {
        auto f=body(b);
        auto o=ownerRange(*this,b);
        U shape=0, trait=0, unit=0, lhs=0, predicates=0, refs=0, constraints=0;
        for (U k=o.base;k<o.base+o.size;++k) {
            auto parent=node(k).parent;
            predicates+=kind(k,"WherePredicate");
            refs+=kind(k,"TraitRef");
            constraints+=kind(k,"AssocItemConstraint");
            if (kind(k,"TraitRef") && corePath(k,4859) && kind(parent,"WherePredicate")) trait=k;
            if (kind(k,"Ty") && node(k).resolution==1 && !node(k).crate &&
                node(k).def==param && kind(parent,"WherePredicate")) lhs=k;
            if (!op(k,"Tup") || !kind(k,"Ty")) continue;
            if (kind(parent,"TraitRef")) shape=k;
            if (kind(parent,"AssocItemConstraint") && equal(text(node(parent).name),"Output") &&
                !args(k).count) unit=parent;
        }
        if (predicates!=1 || refs!=1 || constraints!=1 || !trait || !lhs || !unit ||
            !shape || node(shape).parent!=trait ||
            node(unit).parent!=trait || node(lhs).parent!=node(trait).parent ||
            node(node(lhs).parent).parent!=f.item || args(shape).count!=2) return 0;
        U r=child(shape,0), result=output(child(shape,1));
        if (!corePath(r,callbacks::Span) || leaf(argument(r,0))!=Usize) return 0;
        return result==ByteResult ? U(ByteArgs) : result==ResultChar ? U(CharArgs) : 0;
    }
    MIR_HD Signature readEscape(U b) const {
        auto f=body(b);
        auto a=args(f.item);
        if (f.root!=f.def || f.params>3 || !a.a) return {};
        if (a.c) {
            if (a.c!=1 || a.b!=3 || a.count!=2*f.params+3 ||
                (f.params!=2 && f.params!=3)) return {};
            U param=child(f.item,2*f.params);
            U last=child(f.item,2*f.params-1);
            if (!op(param,"Type") || !op(last,"Ref") || args(last).a!=2 ||
                args(last).count!=2 || node(child(last,1)).def!=node(param).aux ||
                written(child(f.item,1))!=RStr || (f.params==3 && leaf(child(f.item,3))!=TMode))
                return {};
            for (U j=1;j<=2;++j) {
                auto lifetime=child(f.item,2*f.params+j);
                auto ref=child(f.item,j==1 ? 1 : 2*f.params-1);
                if (!op(lifetime,"Elided") || node(lifetime).aux!=node(child(ref,0)).aux) return {};
            }
            U constraint=bound(b,node(param).aux);
            if (!constraint) return {};
            return {{RStr,f.params==2 ? U(MutGeneric) : U(TMode),f.params==3 ? U(MutGeneric) : 0},
                    TUnit,constraint};
        }
        auto sig=signature(b);
        if (sig.result) return sig;
        if (a.count==2*f.params+a.b+1 && f.params==1) {
            U param=written(child(f.item,1)), result=output(child(f.item,2));
            if (param==RStr && (result==ByteLocated || result==MaybeIndex)) return {{param},result,0};
        }
        if (f.params==1 && a.count==4 && a.b==2 && written(child(f.item,1))==MChars)
            return {{MChars},TUnit,0};
        return {};
    }
};
} // namespace lexer_resolved
