#pragma once
#include "declarations.cuh"

namespace iterator_infer {
// Candidate records are declarations, not the method chosen at this site.
MIR_HD inline Selection method(Syntax q,U i,U self,Candidate c) {
    if (c.crate!=2 || !q.visible(i,c)) return {};
    auto name=q.text(c.name), receiver=q.text(c.receiver), sig=q.text(c.signature);
    if (!starts(sig,"Binder { value: fn(") || !contains(sig,"bound_vars: ") ||
        !contains(q.text(c.path),name)) return {};
    if (c.trait && self==TChars && c.generics==1) {
        if (c.owner==3788 && c.method==token::Clone && equal(name,"clone") &&
            contains(receiver,"::Clone") && contains(sig," Self/#0) -> Self/#0,"))
            return {2,c.method,1,0,TChars,RChars};
        if (c.owner==11307 && contains(receiver,"::Iterator") && contains(sig,"::Iterator::Item")) {
            if (c.method==Next && equal(name,"next") && contains(sig,"mut Self/#0) -> "))
                return {2,c.method,1,0,OptChar,MChars};
            if (c.method==token::Nth && equal(name,"nth") && contains(sig,"mut Self/#0, usize) -> "))
                return {2,c.method,2,Usize,OptChar,MChars};
        }
    }
    if (c.trait) return {};
    if (self==OptChar && c.owner==12105 && c.generics==1 && contains(receiver,"::Option<T/#0>")) {
        if (c.method==token::UnwrapOr && equal(name,"unwrap_or") &&
            contains(sig,"::Option<T/#0>, T/#0) -> T/#0,")) return {2,c.method,2,TChar,TChar,0};
        if (c.method==token::Unwrap && equal(name,"unwrap") &&
            contains(sig,"::Option<T/#0>) -> T/#0,")) return {2,c.method,1,0,TChar,0};
    }
    if (self==UnitResult && c.owner==13198 && c.method==token::IsErr && c.generics==2 &&
        equal(name,"is_err") && contains(receiver,"::Result<T/#0, E/#1>") &&
        contains(sig,"::Result<T/#0, E/#1>) -> bool,")) return {2,c.method,1,0,TBool,SharedResult};
    if (self==RStr && c.owner==17417 && c.method==token::Empty && !c.generics &&
        equal(name,"is_empty") && equal(receiver,"str") && contains(sig," str) -> bool,"))
        return {2,c.method,1,0,TBool,RStr};
    if (self==TChar && c.owner==7103 && c.method==token::IsDigit && !c.generics &&
        equal(name,"is_digit") && equal(receiver,"char") && contains(sig,"fn(char, u32) -> bool,"))
        return {2,c.method,2,U32,TBool,0};
    if (c.method==AsStr || c.method==Length || c.method==Chars)
        return applicable(q,i,self,c);
    return {};
}

MIR_HD inline bool accessible(Syntax q,U method,U site) {
    auto d=q.decl(method);
    return d.module==q.decl(site).module || d.visibility==None-1;
}

MIR_HD inline Selection lookup(Syntax q,U i,U self) {
    U name=q.node(q.child(i,0)).name;
    Selection found{};
    if (self==SharedCursor || self==MutCursor || self==Cursor) {
        for (U j=0; j<q.l.bodies; ++j) {
            auto f=q.body(j);
            auto &sig=q.s->sig[j];
            if (sig.self!=Cursor || !sig.result || q.node(f.item).name!=name ||
                !accessible(q,f.item,i) || !equal(q.text(q.node(q.child(f.item,0)).name),"self")) continue;
            if (sig.param[0]!=SharedCursor && (sig.param[0]!=MutCursor || self==SharedCursor)) continue;
            if (found.method) return {};
            found={0,f.def,f.params,sig.param[1],sig.result,sig.param[0]};
        }
        return found;
    }
    for (U j=0; j<*q.suffix(); ++j) {
        auto c=q.candidate(j);
        if (c.name!=name) continue;
        auto choice=method(q,i,self,c);
        if (!choice.method) continue;
        if (found.method) return {};
        found=choice;
    }
    return found;
}
} // namespace iterator_infer
