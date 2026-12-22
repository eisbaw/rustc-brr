#pragma once
#include "method.cuh"

namespace derives {
// match cmp { Ordering::Equal => rest, cmp => cmp }
MIR_HD inline bool MethodCompiler::ordering(U i,U &first,U &rest) const {
    first=child(i);
    U yes=child(i,1), no=child(i,2);
    rest=child(yes,1);
    auto &test=op(child(yes));
    return q.op(i,"Match") && count(i)==3 && count(yes)==2 && count(no)==2 &&
           test.op==TestVariant && test.crate==2 && test.def==30991 &&
           q.op(child(no),"Binding") && local(child(no,1),child(no));
}

MIR_HD inline bool MethodCompiler::discriminants(U i) {
    bool eq=out.method==PartialEq;
    if (eq) {
        if (op(i).op!=Binary || op(i).extra!=Eq || count(i)!=2) return false;
    } else if (!call(i,3937,2)) return false;
    for (U k=0;k<2;++k) {
        U arg=child(i,k+U(!eq));
        if (!eq) {
            if (op(arg).op!=Borrow || op(arg).b!=Shared) return false;
            arg=child(arg);
        }
        if (!call(arg,2537,1) || !local(child(arg,1),k ? rhs : lhs) ||
            !self(Types{q}.arg(type(child(arg)),0))) return false;
    }
    return true;
}

MIR_HD inline bool MethodCompiler::compareFields(U expr,const PatternInfo &a,const PatternInfo &b) {
    bool eq=out.method==PartialEq;
    U sites[3]{}, used=0;
    for (U j=0;j<a.count;++j) {
        if (j+1==a.count) sites[eq ? 0 : j]=expr;
        else if (eq) {
            if (op(expr).op!=Branch || op(expr).extra!=And) return false;
            sites[a.count-1-j]=child(expr,1);
            expr=child(expr);
        } else if (!ordering(expr,sites[j],expr)) return false;
    }
    for (U j=0;j<a.count;++j) {
        U i=out.site=sites[j];
        auto &x=op(i);
        if (eq) {
            if (x.op!=Call || x.crate!=2 || x.def!=30978 || x.count!=2 ||
                q.typed(i)[4]!=2 || q.typed(i)[5]!=30978 || q.site(i).count!=2) return false;
            ++calls;
        } else if (!call(i,3937,2)) return false;
        // Equality may place small scalars first. Preserve generated
        // short-circuit order. Ord must follow declaration order.
        U k=0;
        while (k<a.count && !local(x.a,a.fields[k].binding)) ++k;
        if (k==a.count || (used&(1u<<k)) || (!eq && j!=k) || !local(x.b,b.fields[k].binding))
            return false;
        used|=1u<<k;
        if (eq) {
            if (q.param(q.site(i).first)[1]!=q.site(x.a).type ||
                q.param(q.site(i).first+1)[1]!=q.site(x.b).type) return false;
        } else if (q.param(type(child(i)).first)[1]!=q.param(type(x.a).first+1)[1]) return false;
        auto field=a.fields[k];
        out.compare(field.slot,field.nested);
    }
    return true;
}

MIR_HD inline bool MethodCompiler::compileCompare(U expr) {
    Types types{q};
    if (out.method==PartialCmp) {
        auto &some=op(expr);
        if (!types.core(type(expr),44817) || !types.core(types.arg(type(expr),0),30986) ||
            some.op!=Aggregate || some.crate!=2 || some.def!=44822 || some.count!=1 ||
            !call(some.a,3937,2) || !local(op(some.a).a,lhs) || !local(op(some.a).b,rhs) ||
            !self(types.arg(type(child(some.a)),0))) return false;
        // Option<Ordering>::Some is implicit in this private calling convention.
        out.invoke(out.adt,Ord,true);
        return true;
    }
    bool eq=out.method==PartialEq;
    if (eq ? type(expr).tag!=1 : !types.core(type(expr),30986)) return false;
    U tags=expr, match=0;
    if (payloads) {
        if (eq) {
            if (op(expr).op!=Branch || op(expr).extra!=And) return false;
            tags=child(expr);
            match=child(expr,1);
        } else if (payloads==count(item)) {
            match=expr;
            tags=child(child(match,payloads+1),1);
        } else if (!ordering(expr,tags,match)) return false;
    }
    if (!discriminants(tags)) return false;
    out.prologue();
    out.compare(0);
    if (match) {
        U pair=child(match);
        if (!q.op(match,"Match") || count(match)!=payloads+2 || !q.op(pair,"Tup") ||
            !local(child(pair),lhs) || !local(child(pair,1),rhs)) return false;
        U cursor=1;
        for (U j=0;j<count(item);++j) {
            if (!count(child(item,j))) continue;
            U arm=child(match,cursor++), pat=child(arm);
            PatternInfo a,b;
            if (count(arm)!=2 || !q.op(pat,"Tuple") || count(pat)!=2 ||
                !pattern(child(pat),j,a) || !pattern(child(pat,1),j,b)) return false;
            U next=out.unlessTag(op(child(pat)).b);
            if (!compareFields(child(arm,1),a,b)) return false;
            out.bind(next);
        }
        U fallback=child(match,cursor), value=child(fallback,1);
        if (!q.op(child(fallback),"Wild") || count(fallback)!=2) return false;
        if (eq) {
            if (payloads==count(item)) {
                U block=child(value);
                if (!q.op(value,"Block") || !q.kind(block,"Block") || count(block)!=1 ||
                    !call(child(block),2408,0)) return false;
            } else if (op(value).op!=Literal || !equal(name(value),"Bool(true)")) return false;
        } else if (value!=tags && (q.node(value).crate!=2 || q.node(value).def!=30991)) return false;
    }
    out.imm(0,U(eq));
    out.finish();
    return true;
}
} // namespace derives
