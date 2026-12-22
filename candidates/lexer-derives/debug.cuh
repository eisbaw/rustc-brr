#pragma once
#include "method.cuh"

namespace derives {
MIR_HD inline bool take(const char *&input,const char *label) {
    for (;*label;++label) if (*input++!=*label) return false;
    return true;
}

MIR_HD inline bool MethodCompiler::writeVariant(U v,U i,const PatternInfo &p,bool direct) {
    out.site=i;
    if (direct) {
        // Formatter::write_str or debug_struct_field{1,2,3}_finish.
        U target=p.count ? 14263+2*p.count : 14250;
        if (!call(i,target,2+p.count) || !local(child(i,1),rhs)) return false;
    }
    U literal=direct ? child(i,2) : i;
    const char *names=name(literal);
    if (op(literal).op!=String || !take(names,"Str(\"") || !take(names,name(v))) return false;
    out.event(p.count ? BeginStruct : UnitName,name(v));
    for (U j=0;j<p.count;++j) {
        auto field=p.fields[j];
        U value=child(i,3+j);
        if (j+1==p.count) {
            if (op(value).op!=Borrow || op(value).b!=Shared) return false;
            value=child(value);
        }
        auto label=name(child(v,j));
        if (!local(value,field.binding) || !take(names," ") || !take(names,label)) return false;
        out.event(FieldName,label);
        if (field.nested) out.nestedDebug(field.slot,field.nested);
        else out.event(field.kind,nullptr,field.slot);
    }
    if (p.count) out.event(EndStruct);
    return equal(names,"\", Cooked)");
}

MIR_HD inline bool MethodCompiler::compileDebug(U expr) {
    if (!Types{q}.core(type(expr),45239)) return false;
    // The pinned derive expands unit enums either to individual strings
    // or to byte offsets into one packed string. Verify both explicitly.
    bool indexed=false;
    const char *pool=nullptr;
    U match=expr;
    if (!payloads) {
        if (!local(child(expr,1),rhs)) return false;
        indexed=op(expr).def==14277;
        if (indexed) {
            U literal=child(expr,2);
            pool=name(literal);
            if (!call(expr,14277,3) || op(literal).op!=String || !take(pool,"Str(\"")) return false;
            match=child(expr,3);
        } else {
            if (!call(expr,14250,2)) return false;
            match=child(expr,2);
        }
    }
    if (!q.op(match,"Match") || !local(child(match),lhs) || count(match)!=count(item)+1) return false;
    out.prologue();
    auto cursor=pool;
    for (U j=0;j<count(item);++j) {
        U v=child(item,j), arm=child(match,j+1), result=child(arm,1);
        PatternInfo p;
        if (count(arm)!=2 || !pattern(child(arm),j,p)) return false;
        U next=out.unlessTag(op(child(arm)).b);
        if (indexed) {
            if ((j && !take(cursor," ")) || op(result).op!=Literal ||
                op(result).a!=U(cursor-pool) || !take(cursor,name(v))) return false;
            out.event(UnitName,name(v));
        } else if (!writeVariant(v,result,p,payloads!=0)) return false;
        out.finish();
        out.bind(next);
    }
    out.emit(0xd4200000); // invalid discriminant
    return !indexed || equal(cursor,"\", Cooked)");
}
} // namespace derives
