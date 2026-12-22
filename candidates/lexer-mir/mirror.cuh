#pragma once
#include "image.hpp"

namespace lir {
// Precompute the small set of discriminators needed during threading.
// Type checking and method resolution are already complete at this boundary.
enum Form : U {
    Skip, Bad, ExprBlock, StmtList, Statement, Local, Param, Arm, Pattern,
    PatternField, Path, Lit, Method, Apply, Record, Tuple, Lambda, Ref, Member,
    UnaryExpr, BinaryExpr, Convert, Index, Set, Modify, If, Let, Match, Loop,
    Break, Continue, Ret
};
struct Info {
    Form form;
    U body, parent, rank, firstAdjust, field, binding, derefs, arith;
};
MIR_HD inline Form classify(Image q, U i) {
    auto kind = q.text(q.node(i).kind);
    auto op = q.text(q.node(i).op);
    if (equal(kind,"Expr")) {
#define IS(s, f) if (equal(op,#s)) return f
        IS(Block,ExprBlock); IS(Path,Path); IS(Lit,Lit); IS(MethodCall,Method);
        IS(Call,Apply); IS(Struct,Record); IS(Tup,Tuple); IS(Closure,Lambda);
        IS(AddrOf,Ref); IS(Field,Member); IS(Unary,UnaryExpr); IS(Binary,BinaryExpr);
        IS(Cast,Convert); IS(Index,Index); IS(Assign,Set); IS(AssignOp,Modify);
        IS(If,If); IS(Let,Let); IS(Match,Match); IS(Loop,Loop); IS(Break,Break);
        IS(Continue,Continue); IS(Ret,Ret);
#undef IS
        return Bad;
    }
    if (equal(kind,"Block")) return StmtList;
    if (equal(kind,"Stmt")) return equal(op,"Let") ? Local : Statement;
    if (equal(kind,"Param")) return Param;
    if (equal(kind,"Pat")) return Pattern;
    if (equal(kind,"PatField")) return PatternField;
    if (equal(kind,"Arm")) return Arm;
    return Skip;
}
MIR_HD inline U arithmetic(const char *s) {
    if (equal(s,"Add") || equal(s,"AddAssign")) return Add;
    if (equal(s,"Sub") || equal(s,"SubAssign")) return Sub;
    if (equal(s,"Mul")) return Mul;
    if (equal(s,"Eq")) return Eq;
    if (equal(s,"Ne")) return Ne;
    if (equal(s,"Le")) return Le;
    if (equal(s,"Gt")) return Gt;
    if (equal(s,"Not")) return Not;
    if (equal(s,"And")) return And;
    if (equal(s,"Or")) return Or;
    return Invalid;
}

MIR_HD inline Info mirror(Image q, U i) {
    Info d{classify(q,i),0,q.node(i).parent,None,None,None,None,0,0};
    if (d.form == Skip) return d;
    // QIN5 elides ExprField / LetStmt from the ordered operand edges.
    if (q.kind(d.parent,"LetStmt") || q.kind(d.parent,"ExprField"))
        d.parent = q.node(d.parent).parent;
    for (U j=0; j<q.args(d.parent).count; ++j)
        if (q.child(d.parent,j)==i) d.rank=j;
    // A closure shares its HIR owner with its parent. Stop at the nearest
    // closure expression, leaving construction itself in the enclosing body.
    d.body = q.node(i).owner;
    for (U j=d.parent, depth=0; q.node(j).local; j=q.node(j).parent) {
        if (++depth > q.l.nodes) { d.form=Bad; break; }
        if (q.op(j,"Closure")) { d.body=q.node(j).aux; break; }
    }
    if (d.form==UnaryExpr || d.form==BinaryExpr || d.form==Modify)
        d.arith=arithmetic(q.text(q.node(i).name));
    return d;
}

// Each column has a unique writer, even with multiple adjustments at one site.
MIR_HD inline void decorate(Image q, Info *d, U j) {
    if (j<q.l.adjustments && (!j || q.adj(j-1).node!=q.adj(j).node))
        d[q.adj(j).node].firstAdjust=j;
    if (j<q.l.fields) d[q.field(j)[0]].field=q.field(j)[1];
    if (j<q.l.bindings) d[q.binding(j)[0]].binding=j;
    if (j<q.l.patterns && (!j || q.pattern(j-1)[0]!=q.pattern(j)[0])) {
        U k=j;
        while (k<q.l.patterns && q.pattern(k)[0]==q.pattern(j)[0]) ++k;
        d[q.pattern(j)[0]].derefs=k-j;
    }
}

MIR_HD inline bool lazy(const Info &d) {
    return d.form==BinaryExpr && (d.arith==And || d.arith==Or);
}
MIR_HD inline U paramSite(Image q, const Body &body, U j) {
    U stride=body.root==body.def ? 2 : 1;
    return q.node(q.child(body.item,j*stride)).parent;
}

// Resolve a symbolic enum constructor to its zero-based local discriminant.
// External variants retain their crate-qualified identity for the backend.
MIR_HD inline U discriminant(Image q, U crate, U def) {
    if (crate) return None;
    for (U r=0; r<q.l.owners; ++r) {
        U item=q.owner(r).base;
        if (q.args(item).a!=2 || !q.kind(item,"Item")) continue;
        for (U j=0; j<q.args(item).count; ++j) {
            auto variant=q.args(q.child(item,j));
            if (variant.b==def || variant.c==def) return j;
        }
    }
    return None;
}

MIR_HD inline bool isConstructor(Image q, U callee) {
    // The QIN4 frontend already resolved the constructor in its pinned
    // declaration schema. It produces no diagnostic type strings.
    if (q.p[0]==0x344e4951) return q.typed(callee)[6]!=0;
    // The pinned exporter gives a numeric FnDef but no DefKind column.
    // Read only the first definition's kind, never a generic argument.
    auto name=q.text(q.typed(callee)[0]);
    while (*name && *name!=')') {
        if (starts(name,"::{constructor#")) return true;
        ++name;
    }
    return false;
}

MIR_HD inline U decimal(const char *p) {
    U v=0;
    for (; *p>='0' && *p<='9'; ++p) v=10*v+(*p-'0');
    return v;
}
} // namespace lir
