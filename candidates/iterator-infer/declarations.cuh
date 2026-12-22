#pragma once
#define LEXER_LIBRARY
#include "../lexer-iterator/worker.cu"
#include "../lexer-infer/pipeline.cuh"

namespace iterator_infer {
using namespace infer;

// Closed constructors follow the owner's disjoint dynamic type ranges.
// A local ADT is keyed by its resolved declaration. Neither site numbers
// nor local DefIds are assumptions of inference.
enum Local : U {
    Cursor=FirstDynamic+TypeSlots*MaxBodies, Token, Kind, LiteralKind, Base,
    SharedCursor, MutCursor, OptionToken, UnitResult, SharedResult,
    CharPair, StringFlags, SliceStart, NoChar, BranchChar, FnMutKind,
    OpaqueIterator, EndTypes
};

struct Environment : Syntax {
    MIR_HD void load() const {
        schema();
        token::Record r{};
        if (token::Declarations{*this}.records(r)) return;
        define(Cursor,11,0,0,r.cursor,Erased); define(Token,11,0,0,r.token);
        define(Kind,11,0,0,r.kind); define(LiteralKind,11,0,0,r.literal);
        define(Base,11,0,0,r.base);
        define(SharedCursor,9,0,0,0,Erased,Cursor);
        define(MutCursor,9,1,0,0,Erased,Cursor);
        define(OptionToken,11,0,2,iterator_backend::Option,Token);
        define(UnitResult,11,0,2,45239,TUnit,TUnit);
        define(SharedResult,9,0,0,0,Erased,UnitResult);
        define(CharPair,8,0,0,0,TChar,TChar);
        define(StringFlags,8,0,0,0,Usize,TBool,TBool);
        define(SliceStart,11,0,2,iterator_backend::RangeFrom,Usize);
        define(NoChar,11,0,2,iterator_backend::Option,TNever);
        define(BranchChar,11,0,2,40887,NoChar,TChar);
        define(FnMutKind,3,2);
    }
    MIR_HD U local(U def) const {
        for (U t=Cursor; t<=Base; ++t) if (type(t).def==def) return t;
        return Unknown;
    }
    MIR_HD U simple(U i) const {
        auto n=node(i);
        if (!kind(i,"Ty")) return Unknown;
        if (op(i,"Tup") && !args(i).count) return TUnit;
        if (n.resolution==1 && !n.crate && op(i,"Path")) return local(n.def);
        return leaf(i);
    }
    MIR_HD U annotation(U i,U parent,U self) const {
        auto n=node(i);
        if (op(i,"Ref") && args(i).count==2) {
            auto target=node(child(i,1));
            if (self==Cursor && target.resolution==4 && !target.crate && target.def==parent)
                return args(i).a==1 ? SharedCursor : args(i).a==2 ? U(MutCursor) : U(Unknown);
            return written(i);
        }
        if (op(i,"Tup") && args(i).count==3 && simple(child(i,0))==Usize &&
            simple(child(i,1))==TBool && simple(child(i,2))==TBool) return StringFlags;
        if (n.resolution!=1 || n.crate!=2 || (n.def!=44817 && n.def!=45239)) return simple(i);
        U terms[2]{}, count=0;
        for (U j=0; j<p[5]; ++j) {
            auto a=arguments()+3*j;
            if (node(a[0]).parent!=i) continue;
            if (count==2 || a[2]!=2) return Unknown;
            terms[count++]=simple(a[1]);
        }
        if (n.def==44817 && count==1 && terms[0]==TChar) return OptChar;
        if (n.def==45239 && count==2 && terms[0]==TUnit && terms[1]==TUnit) return UnitResult;
        return Unknown;
    }
    MIR_HD Signature read(U b) const {
        if (!type(Cursor).def) return {};
        auto f=body(b);
        auto a=args(f.item);
        if (f.root!=f.def || f.params>2 || !a.a || a.c) return {};
        Signature sig{};
        if (equal(text(f.kind),"Const") && a.count==1 && simple(child(f.item,0))==TChar) {
            sig.result=TChar;
            return sig;
        }
        if ((!equal(text(f.kind),"Fn") && !equal(text(f.kind),"AssocFn")) || a.b>1 ||
            a.count<2*f.params+a.b || a.count>2*f.params+a.b+1) return {};
        if (a.b && !op(child(f.item,a.count-1),"Elided")) return {};
        if (kind(f.item,"ImplItem")) {
            U impl=node(f.item).parent;
            if (!equal(text(decl(impl).description),"Impl { of_trait: false }") ||
                node(impl).aux>=l.nodes || !f.params) return {};
            sig.self=simple(node(impl).aux);
            if (!sig.self) return {};
        }
        for (U j=0; j<f.params; ++j) {
            sig.param[j]=annotation(child(f.item,2*j+1),f.parent,sig.self);
            if (!sig.param[j]) return {};
        }
        if (a.count==2*f.params+a.b) sig.result=TUnit;
        else {
            U result=child(f.item,2*f.params);
            sig.result=op(result,"OpaqueDef") ? OpaqueIterator : annotation(result,f.parent,sig.self);
        }
        return sig;
    }
    // Return the record's item or variant. A unit variant can also be
    // resolved by its value constructor id.
    MIR_HD U recordItem(U def,U &t) const {
        for (U j=0; j<l.owners; ++j) {
            U i=owner(j).base;
            U id=local(node(i).owner);
            if (!id || !kind(i,"Item")) continue;
            if (id==Cursor || id==Token) {
                if (node(i).owner==def) { t=id; return i; }
                continue;
            }
            for (U k=0; k<args(i).count; ++k) {
                U v=child(i,k);
                if (args(v).b==def || args(v).c==def) { t=id; return v; }
            }
        }
        return 0;
    }
    MIR_HD U fieldType(U item,U name,U &index) const {
        for (U j=0; j<args(item).count; ++j) {
            U site=child(item,j);
            if (node(site).name!=name || args(site).count!=1) continue;
            index=j;
            return simple(child(site,0));
        }
        return Unknown;
    }
};
} // namespace iterator_infer
