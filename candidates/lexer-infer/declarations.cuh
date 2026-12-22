#pragma once
#include "../lexer-parallel/schedule.cuh"

namespace infer {
using namespace native;

// QIN4 describes declarations but doesn't export numeric core signatures.
// These finite type constructors and trait schemas target one checked core.
// No local DefId or site number is stable across inputs.
enum Ty : U {
    Unknown, TBool, TChar, I32, U8, U32, Usize, Str, TNever, TUnit,
    TMode, Error, TChars, RStr, RRStr, RChars, MChars, RChar, RU32,
    OptChar, OptNum, ROptChar, OffsetError, ResultChar, ResultNum, Located,
    Residual, FlowChar, FlowNum, ErrorArgs, FirstDynamic
};
constexpr U TypeSlots=32, MaxAdjust=512, MaxDepth=96;
constexpr U TypeArgs=4, SiteAdjustments=3;
constexpr U Erased=None;
MIR_HD inline U payload(U ty) {
    switch (ty) {
    case ResultChar: case Located: case OptChar: case FlowChar: return TChar;
    case ResultNum: case OptNum: case FlowNum: return U32;
    default: return Unknown;
    }
}
MIR_HD inline U errorType(U ty) {
    return ty==Located ? OffsetError : ty==ResultChar || ty==ResultNum ? Error : Unknown;
}
MIR_HD inline U resultOf(U t,U e) {
    if (t==TChar && e==OffsetError) return Located;
    if (e==Error && t==TChar) return ResultChar;
    if (e==Error && t==U32) return ResultNum;
    return Unknown;
}

struct Candidate {
    U crate, method, owner, trait, name, path, receiver, signature, generics;
};
struct Declaration { U def, module, visibility, description; };
struct Signature { U param[3], result, self; };
struct Frame { U site, expected, step; };
struct State {
    Signature sig[MaxBodies];
    U adjustments[MaxBodies], mode, error;
    Tick failure[MaxBodies];
    Frame frames[MaxBodies][MaxDepth];
};
#ifdef GPU_LEXER_DATAFLOW
struct Ready;
#endif
struct Syntax : Image {
    State *s;
    Info *info;
    Adjustment *pending;
#ifdef GPU_LEXER_DATAFLOW
    Ready *ready=nullptr;
#endif

    MIR_HD const U *arguments() const { return p+l.body+7*l.bodies; }
    MIR_HD const U *suffix() const { return p+l.strings+(p[7]+3)/4; }
    MIR_HD const Declaration &decl(U i) const {
        return reinterpret_cast<const Declaration*>(suffix()+1)[i];
    }
    MIR_HD const Candidate &candidate(U i) const {
        return reinterpret_cast<const Candidate*>(&decl(0)+l.nodes)[i];
    }
    MIR_HD bool visible(U site, Candidate c) const {
        if (!c.trait) return true;
        auto n=node(site);
        auto list=arguments()+3*p[5]+3*n.traits;
        for (U j=0; j<n.ntraits; ++j,list+=3)
            if (list[0]==site && list[1]==c.crate && list[2]==c.owner) return true;
        return false;
    }
    MIR_HD U find(U def) const {
        for (U b=0; b<l.bodies; ++b) if (body(b).def==def) return b;
        return None;
    }
    MIR_HD U enumeration(const char *name) const {
        U found=0;
        for (U j=0; j<l.owners; ++j) {
            U i=owner(j).base;
            if (args(i).a!=2 || !kind(i,"Item") || !equal(text(node(i).name),name)) continue;
            if (found) return 0;
            found=i;
        }
        return found;
    }
    MIR_HD U enumType(U def) const {
        if (s->mode && def==node(s->mode).owner) return TMode;
        if (s->error && def==node(s->error).owner) return Error;
        return Unknown;
    }
    MIR_HD U variant(U def) const {
        for (U j=0; j<2; ++j) {
            U item=j ? s->mode : s->error;
            for (U k=0; k<args(item).count; ++k) {
                auto v=args(child(item,k));
                if (v.c==def || v.b==def) return j ? TMode : Error;
            }
        }
        return Unknown;
    }
    MIR_HD U leaf(U i) const {
        auto n=node(i);
        if (!kind(i,"Ty") || !op(i,"Path")) return Unknown;
        if (n.resolution==6) {
            auto primitive=text(n.def);
            if (equal(primitive,"PrimTy(Str)")) return Str;
            if (equal(primitive,"PrimTy(Bool)")) return TBool;
            if (equal(primitive,"PrimTy(Char)")) return TChar;
            if (equal(primitive,"PrimTy(Uint(usize))")) return Usize;
            if (equal(primitive,"PrimTy(Uint(u8))")) return U8;
            if (equal(primitive,"PrimTy(Uint(u32))")) return U32;
        }
        if (n.resolution!=1) return Unknown;
        if (!n.crate) return enumType(n.def);
        return n.crate==2 && n.def==47451 ? TChars : Unknown;
    }
    MIR_HD U written(U i) const {
        auto n=node(i);
        if (op(i,"Ref") && args(i).count==2) {
            U t=leaf(child(i,1));
            if (args(i).a==1 && t==Str) return RStr;
            if (args(i).a==2 && t==TChars) return MChars;
            return Unknown;
        }
        if (n.resolution!=1 || n.crate!=2 || n.def!=45239) return leaf(i);
        U terms[2]{}, count=0;
        for (U j=0; j<p[5]; ++j) {
            auto a=arguments()+3*j;
            if (node(a[0]).parent!=i) continue;
            if (count==2 || a[2]!=2) return Unknown;
            terms[count++]=a[1];
        }
        if (count!=2) return Unknown;
        U e=terms[1], err=leaf(e);
        if (op(e,"Tup") && args(e).count==2 &&
            leaf(child(e,0))==Usize && leaf(child(e,1))==Error) err=OffsetError;
        return resultOf(leaf(terms[0]),err);
    }
    MIR_HD Signature signature(U b) const {
        Signature sig{};
        Body f=body(b);
        auto a=args(f.item);
        if (f.root!=f.def || f.params>3 || a.count!=2*f.params+1+a.b ||
            !a.a || a.c || (!equal(text(f.kind),"Fn") && !equal(text(f.kind),"AssocFn"))) return {};
        for (U j=a.count-a.b; j<a.count; ++j)
            if (!op(child(f.item,j),"Elided")) return {};
        if (kind(f.item,"ImplItem")) {
            U impl=node(f.item).parent;
            if (!equal(text(decl(impl).description),"Impl { of_trait: false }") ||
                node(impl).aux>=l.nodes || !f.params) return {};
            sig.self=leaf(node(impl).aux);
            if (!sig.self) return {};
        }
        for (U j=0; j<f.params; ++j) {
            U ty=child(f.item,2*j+1);
            auto n=node(ty);
            sig.param[j]=n.resolution==4 && !n.crate && n.def==f.parent ? sig.self : written(ty);
            if (!sig.param[j]) return {};
        }
        sig.result=written(child(f.item,2*f.params));
        return sig;
    }

    // Numeric views are allocated after the uploaded bytes, in the same
    // address space as the immutable HIR and declarations. Each writer owns
    // a disjoint range, including the closure sites of its HIR owner.
    template<class T> MIR_HD T *table(U at) const { return reinterpret_cast<T*>(const_cast<U*>(p)+at); }
    MIR_HD Site &record(U i) const { return table<Site>(l.site)[i]; }
    MIR_HD Row<12> &target(U i) const { return table<Row<12>>(l.typed)[i]; }
    MIR_HD void params(U first,U a,U b=0,U c=0,U d=0) const {
        U values[]={a,b,c,d};
        for (U k=0; k<4 && values[k]; ++k) {
            U t=values[k];
            table<Row<3>>(l.parameter)[first+k]=t==Erased ? Row<3>{{2,0,0}} : Row<3>{{1,t,0}};
        }
    }
    MIR_HD void define(U id,U tag,U aux=0,U crate=0,U def=0,U a=0,U b=0,U c=0,U d=0) const {
        U start=TypeArgs*(id-1);
        params(start,a,b,c,d);
        table<Type>(l.type)[id-1]={tag,aux,crate,def,start,U(!!a+!!b+!!c+!!d)};
    }
    MIR_HD void schema() const {
        s->mode=enumeration("Mode");
        s->error=enumeration("EscapeError");
        define(TBool,1); define(TChar,2); define(I32,3,3);
        define(U8,4,1); define(U32,4,3); define(Usize,4); define(Str,6);
        define(TNever,7); define(TUnit,8);
        define(TMode,11,0,0,node(s->mode).owner);
        define(Error,11,0,0,node(s->error).owner);
        define(TChars,11,0,2,47451,Erased);
        define(RStr,9,0,0,0,Erased,Str); define(RRStr,9,0,0,0,Erased,RStr);
        define(RChars,9,0,0,0,Erased,TChars); define(MChars,9,1,0,0,Erased,TChars);
        define(RChar,9,0,0,0,Erased,TChar); define(RU32,9,0,0,0,Erased,U32);
        define(OptChar,11,0,2,44817,TChar); define(OptNum,11,0,2,44817,U32);
        define(ROptChar,9,0,0,0,Erased,OptChar);
        define(OffsetError,8,0,0,0,Usize,Error);
        define(ResultChar,11,0,2,45239,TChar,Error); define(ResultNum,11,0,2,45239,U32,Error);
        define(Located,11,0,2,45239,TChar,OffsetError); define(Residual,11,0,2,45239,TNever,Error);
        define(FlowChar,11,0,2,40887,Residual,TChar); define(FlowNum,11,0,2,40887,Residual,U32);
        define(ErrorArgs,8,0,0,0,Error);
    }
};
} // namespace infer
