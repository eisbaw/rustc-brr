#pragma once
#include "declarations.cuh"

namespace infer {
MIR_HD inline bool contains(const char *text, const char *part) {
    for (; *text; ++text) if (starts(text,part)) return true;
    return false;
}
struct Selection { U crate, method, arity, argument, result, borrow; };

// Search the supplied candidate inventory, including homonyms on other
// impls. For every applicable intrinsic require the pinned receiver,
// generic arity and declaration shape. QIN4 has two path renderings.
MIR_HD inline Selection applicable(Syntax q,U i,U self,Candidate c) {
    if (c.crate!=2 || !q.visible(i,c)) return {};
    auto receiver=q.text(c.receiver), sig=q.text(c.signature), name=q.text(c.name);
    if (!starts(sig,"Binder { value: fn(") || !contains(sig,"bound_vars: ") ||
        !contains(q.text(c.path),name)) return {};
    // Chars: Iterator<Item=char>, impl 16686. str is not an
    // ExactSizeIterator, even when that trait contributes a len candidate.
    if (c.trait) {
        if (self==MChars && c.owner==11307 && c.method==Next && c.generics==1 &&
            equal(name,"next") && contains(receiver,"::Iterator") &&
            contains(sig,"mut Self/#0) -> ") && contains(sig,"::Iterator::Item"))
            return {2,Next,1,0,OptChar,MChars};
        return {};
    }
    if (self==RStr && c.owner==17417 && equal(receiver,"str") && !c.generics) {
        if (c.method==Length && equal(name,"len") && contains(sig," str) -> usize,"))
            return {2,Length,1,0,Usize,RStr};
        if (c.method==Chars && equal(name,"chars") && contains(sig," str) -> ") && contains(sig,"::Chars<"))
            return {2,Chars,1,0,TChars,RStr};
    }
    if (self==TChar && c.owner==7103 && equal(receiver,"char") && !c.generics) {
        if (c.method==Ascii && equal(name,"is_ascii") && contains(sig," char) -> bool,"))
            return {2,Ascii,1,0,TBool,RChar};
        if (c.method==Digit && equal(name,"to_digit") && contains(sig,"fn(char, u32) -> ") &&
            contains(sig,"::Option<u32>,")) return {2,Digit,2,U32,OptNum,0};
    }
    if (self==TChars && c.owner==16705 && c.method==AsStr && c.generics==1 &&
        equal(name,"as_str") && contains(receiver,"::Chars<'a/#0>") &&
        contains(sig,"::Chars<'a/#0>) -> &'a/#0 str,")) return {2,AsStr,1,0,RStr,RChars};
    if ((self==OptChar || self==OptNum) && c.owner==12105 && contains(receiver,"::Option<T/#0>")) {
        if (self==OptChar && c.method==IsSome && c.generics==1 && equal(name,"is_some") &&
            contains(sig,"::Option<T/#0>) -> bool,")) return {2,IsSome,1,0,TBool,ROptChar};
        if (c.method==OkOr && c.generics==2 && equal(name,"ok_or") &&
            contains(sig,"::Option<T/#0>, E/#1) -> ") && contains(sig,"::Result<T/#0, E/#1>,"))
            return {2,OkOr,2,0,0,0};
        if (c.method==OkOrElse && c.generics==3 && equal(name,"ok_or_else") &&
            contains(sig,"::Option<T/#0>, F/#2) -> ") && contains(sig,"::Result<T/#0, E/#1>,"))
            return {2,OkOrElse,2,0,0,0};
    }
    if (errorType(self) && c.owner==13198 && c.method==MapErr && c.generics==4 &&
        equal(name,"map_err") && contains(receiver,"::Result<T/#0, E/#1>") &&
        contains(sig,"::Result<T/#0, E/#1>, O/#3) -> ") && contains(sig,"::Result<T/#0, F/#2>,"))
        return {2,MapErr,2,0,0,0};
    return {};
}

MIR_HD inline Selection resolve(Syntax q,U i,U self) {
    U name=q.node(q.child(i,0)).name;
    Selection found{};
    for (U j=0; j<*q.suffix(); ++j) {
        auto c=q.candidate(j);
        if (c.name!=name) continue;
        Selection candidate=applicable(q,i,self,c);
        if (candidate.method) {
            if (found.method) return {};
            found=candidate;
        }
    }
    for (U b=0; b<q.l.bodies; ++b) {
        auto f=q.body(b);
        auto &sig=q.s->sig[b];
        if (!sig.self || sig.self!=self || sig.param[0]!=self || !sig.result ||
            q.node(f.item).name!=name || q.decl(f.item).module!=q.decl(i).module ||
            !equal(q.text(q.node(q.child(f.item,0)).name),"self")) continue;
        if (found.method) return {};
        found={0,f.def,f.params,sig.param[1],sig.result,0};
    }
    return found;
}
} // namespace infer
