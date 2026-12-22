#pragma once
#include "assembly.cuh"

namespace derives {
enum Family : U { ErrorKind, ModeKind, TokenKind, LiteralKind, BaseKind, Families };
MIR_HD inline U family(const char *s) {
    return equal(s,"EscapeError") ? ErrorKind : equal(s,"Mode") ? ModeKind :
           equal(s,"TokenKind") ? TokenKind : equal(s,"LiteralKind") ? LiteralKind :
           equal(s,"Base") ? BaseKind : Families;
}
MIR_HD inline U required(U id) {
    U debug=1u<<Debug, clone=1u<<CloneValue, eq=1u<<PartialEq;
    if (id==ErrorKind) return debug|eq;
    if (id==ModeKind) return debug|clone;
    U mask=debug|clone|eq|(1u<<PartialCmp)|(1u<<Ord);
    return id==BaseKind ? mask : mask|(1u<<AssertEq);
}
MIR_HD inline U methodFor(U trait,const char *name) {
    switch (trait) {
    case 14206: return equal(name,"fmt") ? Debug : Other;
    case 3788: return equal(name,"clone") ? CloneValue : Other;
    case 30976: return equal(name,"eq") ? PartialEq : Other;
    case 3883: return equal(name,"assert_fields_are_eq") ? AssertEq : Other;
    case 31047: return equal(name,"partial_cmp") ? PartialCmp : Other;
    case 3936: return equal(name,"cmp") ? Ord : Other;
    default: return Other;
    }
}

struct FieldInfo {
    U binding, slot, kind, nested;
};
struct PatternInfo {
    FieldInfo fields[3];
    U count;
};

// Recognize the pinned generated bodies by their typed operations. This is
// a specialization of rustc's builtin derives, not arbitrary trait impls.
struct MethodCompiler {
    Image q;
    Module m;
    Body f;
    Code &out;
    U item=0, lhs=0, rhs=0, payloads=0, calls=0;
    MIR_HD const char *name(U i) const { return q.text(q.node(i).name); }
    MIR_HD U count(U i) const { return q.args(i).count; }
    MIR_HD U child(U i,U j=0) const { return j<count(i) ? q.child(i,j) : 0; }
    MIR_HD const Instruction &op(U i) const { return m.code[middle(i)]; }
    MIR_HD Type type(U i) const { return Types{q}.get(q.site(i).type); }
    MIR_HD bool local(U i,U binding) const {
        auto n=q.node(i);
        return q.op(i,"Path") && n.resolution==2 && n.def==binding && binding &&
               q.site(i).type==q.site(binding).type;
    }
    MIR_HD bool self(Type t) const { return t.tag==11 && !t.crate && t.def==out.adt; }
    MIR_HD bool call(U i,U def,U args) {
        auto &x=op(i);
        if (!q.op(i,"Call") || count(i)!=args+1 || x.op!=Call || x.crate!=2 ||
            x.def!=def || x.count!=args || x.body!=f.def || !x.unwind) return false;
        U callee=child(i);
        auto fn=type(callee);
        if (fn.tag!=12 || fn.crate!=2 || fn.def!=def) return false;
        ++calls;
        return true;
    }
    MIR_HD bool fieldType(U field,Type t,U &kind,U &nested) const {
        Declarations check{q};
        U ty=child(field);
        if (t.tag==1 && check.primitive(ty,"PrimTy(Bool)")) kind=Boolean;
        else if (t.tag==4 && !t.aux && check.primitive(ty,"PrimTy(Uint(usize))")) kind=Size;
        else if (t.tag==11 && !t.crate && check.path(ty,t.def)) {
            nested=t.def;
            kind=0;
        } else return false;
        return true;
    }
    MIR_HD bool pattern(U i,U ordinal,PatternInfo &p) {
        out.site=i;
        U v=child(item,ordinal);
        auto &test=op(i);
        if (!v || !self(type(i)) || test.op!=TestVariant || test.crate ||
            test.b!=ordinal || !test.next || !test.other) return false;
        p.count=count(v);
        if (!p.count) return q.op(i,"Expr") && test.def==q.args(v).c;
        if (p.count>3 || !q.op(i,"Struct") || count(i)!=p.count || test.def!=q.args(v).b)
            return false;
        U slot=1;
        for (U j=0;j<p.count;++j) {
            U field=child(v,j), pat=child(i,j), id=child(pat);
            out.site=pat;
            auto place=m.code[begin(id)];
            auto ref=type(id);
            if (!q.kind(pat,"PatField") || !equal(name(pat),name(field)) ||
                !q.op(id,"Binding") || q.node(id).aux!=id ||
                place.op!=PatternPlace || place.a!=i || place.b!=j || ref.tag!=9 || ref.aux)
                return false;
            auto &a=p.fields[j];
            a={id,slot,0,0};
            if (!fieldType(field,Types{q}.arg(ref,1),a.kind,a.nested)) return false;
            // LiteralKind occupies four words when embedded in TokenKind.
            slot+=a.nested && family(name(item))==TokenKind ? 4 : 1;
        }
        return slot<=6;
    }
    MIR_HD bool assertions(U block) {
        bool clone=out.method==CloneValue;
        // The compiler inserts a zero-sized assertion for each distinct
        // field type. Materialize no code for AssertParamIs{Clone,Eq}.
        U fieldTypes[3]{}, n=0;
        for (U k=0;k<count(item);++k) {
            U variant=child(item,k);
            for (U j=0;j<count(variant);++j) {
                U field=child(variant,j), ty=child(field), def=q.node(ty).def;
                U slot=0;
                while (slot<n && fieldTypes[slot]!=def) ++slot;
                if (slot<n) continue;
                if (n==3) return false;
                fieldTypes[n]=def;
                U stmt=child(block,n++), pat=child(stmt);
                auto t=type(pat);
                U kind=0, nested=0;
                if (!q.op(stmt,"Let") || !q.op(pat,"Wild") ||
                    m.code[begin(pat)].op!=Declare || !Types{q}.core(t,clone ? 3797 : 3887) ||
                    !fieldType(field,Types{q}.arg(t,0),kind,nested)) return false;
            }
        }
        if (count(block)!=n+U(clone)) return false;
        if (clone) {
            U unary=child(block,n);
            if (!self(type(unary)) || !q.op(unary,"Unary") || !equal(name(unary),"Deref") ||
                !local(child(unary),lhs)) return false;
            out.clone();
        }
        return true;
    }

    MIR_HD bool compileDebug(U expr);
    MIR_HD bool compareFields(U expr,const PatternInfo &a,const PatternInfo &b);
    MIR_HD bool compileCompare(U expr);
    MIR_HD bool ordering(U i,U &first,U &rest) const;
    MIR_HD bool discriminants(U i);
    MIR_HD bool writeVariant(U v,U i,const PatternInfo &p,bool direct);

    MIR_HD bool compile(U b) {
        auto impl=q.node(q.node(f.item).parent);
        if (!q.kind(f.item,"ImplItem") || impl.resolution!=1 || impl.crate!=2) return true;
        out.method=methodFor(impl.def,name(f.item));
        if (!out.method) return true;
        out.def=f.def;
        out.site=f.item;
        auto t=q.node(impl.aux);
        if (m.fn[b].error || t.resolution!=1 || t.crate || f.root!=f.def ||
            f.parent!=impl.owner) return false;
        out.adt=t.def;
        for (U j=0;j<q.l.owners;++j)
            if (q.owner(j).def==out.adt) item=q.owner(j).base;
        if (!item || q.args(item).a!=2 || family(name(item))==Families) return false;
        for (U j=0;j<count(item);++j) payloads+=count(child(item,j))!=0;
        bool assertion=out.method==CloneValue || out.method==AssertEq;
        lhs=child(f.item);
        rhs=child(f.item,2);
        auto ref=type(lhs);
        if (ref.tag!=9 || ref.aux || !self(Types{q}.arg(ref,1)) ||
            f.params!=(assertion ? 1u : 2u)) return false;
        if (!assertion) {
            auto arg=type(rhs);
            if (out.method==Debug) {
                if (arg.tag!=9 || !arg.aux || !Types{q}.core(Types{q}.arg(arg,1),14175)) return false;
            } else if (q.site(rhs).type!=q.site(lhs).type) return false;
        }
        U block=child(f.value);
        if (!q.op(f.value,"Block") || !q.kind(block,"Block")) return false;
        if (assertion) return assertions(block);
        if (count(block)!=1) return false;
        U expr=child(block);
        if (out.method==Debug) return compileDebug(expr);
        return compileCompare(expr);
    }
};
} // namespace derives
