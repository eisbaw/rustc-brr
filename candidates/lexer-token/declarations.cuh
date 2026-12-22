#pragma once
#include "../lexer-parallel/index.cuh"

namespace token {
using namespace native;

struct Record { U cursor, token, kind, literal, base; };

// The caller decodes packed words by ordinal. Check the resolved HIR
// declarations before using those ordinals or erasing lifetime arguments.
struct Declarations {
    const Image &q;

    MIR_HD bool path(U i, U def, U crate=0) const {
        if (i>=q.l.nodes || !q.kind(i,"Ty") || !q.op(i,"Path")) return false;
        auto &n=q.node(i);
        return n.resolution==1 && n.crate==crate && n.def==def;
    }
    MIR_HD bool primitive(U i, const char *name) const {
        auto &n=q.node(i);
        return q.kind(i,"Ty") && q.op(i,"Path") && n.resolution==6 && equal(q.text(n.def),name);
    }
    // A lifetime use and its GenericParam carry the same resolved DefId
    // in aux. Type-table regions are erased, and names alone can shadow.
    MIR_HD U binder(U item, const char *kind) const {
        U found=None;
        for (U i=item+1; i<q.l.nodes && q.node(i).owner==q.node(item).owner; ++i) {
            if (q.node(i).parent!=item || !q.kind(i,"GenericParam")) continue;
            if (found!=None || !q.op(i,kind)) return None;
            found=q.node(i).aux;
        }
        return found;
    }
    MIR_HD bool lifetime(U ty, U binding) const {
        if (binding==None) return false;
        // Generic arguments follow the body table, as triples of
        // path segment, argument site and argument kind.
        auto a=q.p+q.l.body+7*q.l.bodies;
        bool found=false;
        for (U j=0; j<q.p[5]; ++j,a+=3) {
            if (q.node(a[0]).parent!=ty) continue;
            if (found || a[2]!=1 || !q.kind(a[1],"Lifetime") || q.node(a[1]).aux!=binding)
                return false;
            found=true;
        }
        return found;
    }
    MIR_HD bool reference(U ty, U binding, bool mut=false) const {
        if (binding==None || !q.op(ty,"Ref") || q.args(ty).count!=2 ||
            q.args(ty).a!=(mut ? 2u : 1u)) return false;
        U region=q.child(ty,0);
        return q.kind(region,"Lifetime") && q.node(region).aux==binding;
    }
    MIR_HD bool string(U ty, U binding) const {
        return reference(ty,binding) && primitive(q.child(ty,1),"PrimTy(Str)");
    }
    MIR_HD U field(U item, U ordinal, const char *name) const {
        U i=q.child(item,ordinal);
        return q.kind(i,"Field") && equal(q.text(q.node(i).name),name) && q.args(i).count==1
            ? q.child(i,0) : 0;
    }
    MIR_HD bool flag(U item, U ordinal, const char *name) const {
        return primitive(field(item,ordinal,name),"PrimTy(Bool)");
    }
    MIR_HD bool size(U item, U ordinal, const char *name) const {
        return primitive(field(item,ordinal,name),"PrimTy(Uint(usize))");
    }
    struct Variant { const char *name; U fields=0; };
    template<unsigned N>
    MIR_HD bool variants(U item, const Variant (&expected)[N]) const {
        if (q.args(item).a!=2 || q.args(item).count!=N) return false;
        for (U j=0; j<N; ++j) {
            U i=q.child(item,j);
            auto v=expected[j];
            if (!q.kind(i,"Variant") || !equal(q.text(q.node(i).name),v.name) ||
                q.args(i).a!=(v.fields ? 3u : 1u) || q.args(i).count!=v.fields) return false;
        }
        return true;
    }
    MIR_HD bool kinds(U item, U literal) const {
        const Variant expected[]={
            {"LineComment"},{"BlockComment",1},{"Whitespace"},{"Ident"},{"RawIdent"},
            {"Literal",2},{"Lifetime",1},{"Semi"},{"Comma"},{"Dot"},{"OpenParen"},
            {"CloseParen"},{"OpenBrace"},{"CloseBrace"},{"OpenBracket"},{"CloseBracket"},
            {"At"},{"Pound"},{"Tilde"},{"Question"},{"Colon"},{"Dollar"},{"Eq"},{"Not"},
            {"Lt"},{"Gt"},{"Minus"},{"And"},{"Or"},{"Plus"},{"Star"},{"Slash"},
            {"Caret"},{"Percent"},{"Unknown"}
        };
        return variants(item,expected) && flag(q.child(item,1),0,"terminated") &&
            path(field(q.child(item,5),0,"kind"),literal) &&
            size(q.child(item,5),1,"suffix_start") && flag(q.child(item,6),0,"starts_with_number");
    }
    MIR_HD bool literals(U item, U base) const {
        const Variant expected[]={
            {"Int",2},{"Float",2},{"Char",1},{"Byte",1},{"Str",1},{"ByteStr",1},
            {"RawStr",3},{"RawByteStr",3}
        };
        if (!variants(item,expected)) return false;
        for (U j=0; j<2; ++j) {
            U v=q.child(item,j);
            if (!path(field(v,0,"base"),base) || !flag(v,1,j ? "empty_exponent" : "empty_int"))
                return false;
        }
        for (U j=2; j<6; ++j)
            if (!flag(q.child(item,j),0,"terminated")) return false;
        for (U j=6; j<8; ++j) {
            U v=q.child(item,j);
            if (!size(v,0,"n_hashes") || !flag(v,1,"started") || !flag(v,2,"terminated"))
                return false;
        }
        return true;
    }
    MIR_HD bool cursorShape(U cursor) const {
        if (q.args(cursor).a!=4 || q.args(cursor).count!=2) return false;
        U chars=field(cursor,1,"chars");
        return size(cursor,0,"initial_len") && path(chars,47451,2) &&
            lifetime(chars,binder(cursor,"Lifetime"));
    }
    MIR_HD bool tokenShape(U token, U kind) const {
        return q.args(token).a==4 && q.args(token).count==2 &&
            path(field(token,0,"kind"),kind) && size(token,1,"len");
    }
    MIR_HD bool baseShape(U base) const {
        const Variant bases[]={{"Binary"},{"Octal"},{"Hexadecimal"},{"Decimal"}};
        return variants(base,bases);
    }
    // Return the offending declaration site, None for a missing item.
    MIR_HD U records(Record &r) const {
        U cursor=0, token=0, kind=0, literal=0, base=0;
        for (U j=0; j<q.l.owners; ++j) {
            U i=q.owner(j).base;
            if (!q.kind(i,"Item")) continue;
            auto name=q.text(q.node(i).name);
            U *slot=equal(name,"Cursor") ? &cursor : equal(name,"Token") ? &token :
                equal(name,"TokenKind") ? &kind : equal(name,"LiteralKind") ? &literal :
                equal(name,"Base") ? &base : nullptr;
            if (!slot) continue;
            if (*slot) return i;
            *slot=i;
        }
        if (!(cursor && token && kind && literal && base)) return None;
        r={q.node(cursor).owner,q.node(token).owner,q.node(kind).owner,
           q.node(literal).owner,q.node(base).owner};
        if (!cursorShape(cursor)) return cursor;
        if (!tokenShape(token,r.kind)) return token;
        if (!kinds(kind,r.literal)) return kind;
        if (!literals(literal,r.base)) return literal;
        return baseShape(base) ? 0 : base;
    }

    // Function children interleave parameter patterns and written types,
    // followed by the written result (absent for implicit unit) and generics.
    MIR_HD bool signature(Body f, U params, U elided, bool result=true) const {
        auto a=q.args(f.item);
        if (f.params!=params || !a.a || a.c || a.b!=elided ||
            a.count!=2*params+result+elided) return false;
        if (!elided) return true;
        U param=q.child(f.item,a.count-1);
        return q.kind(param,"GenericParam") && q.op(param,"Elided") && q.node(param).parent==f.item;
    }
    MIR_HD bool entry(Body f, const Record &r) const {
        return q.kind(f.item,"Item") && q.kind(q.node(f.item).parent,"Crate") &&
            signature(f,1,1) && string(q.child(f.item,1),q.node(q.child(f.item,3)).aux) &&
            path(q.child(f.item,2),r.token);
    }
    // In this profile each receiver borrow has its own method-local
    // lifetime. Tying it to the Cursor input would extend it across calls.
    MIR_HD bool receiver(Body f) const {
        auto count=q.args(f.item).count;
        bool result=count==2*f.params+2;
        if (!f.params || !signature(f,f.params,1,result)) return false;
        U input=q.child(f.item,1), binding=q.child(f.item,count-1);
        if (!reference(input,q.node(binding).aux,q.args(input).a==2)) return false;
        auto &self=q.node(q.child(input,1));
        return self.resolution==4 && !self.crate && self.def==f.parent;
    }
    enum Method : U { CursorNew=1, TokenNew=2, CharsMethod=4, Advance=8 };
    MIR_HD bool method(Body f, const Record &r, Method role) const {
        if (!q.kind(f.item,"ImplItem")) return false;
        U impl=q.node(f.item).parent, self=q.node(impl).aux;
        if (role==TokenNew)
            return path(self,r.token) && signature(f,2,0) && path(q.child(f.item,1),r.kind) &&
                primitive(q.child(f.item,3),"PrimTy(Uint(usize))") && path(q.child(f.item,4),r.token);
        if (!path(self,r.cursor)) return false;
        bool advance=role==Advance, ctor=role==CursorNew;
        U binding=binder(impl,advance ? "Elided" : "Lifetime");
        if (!lifetime(self,binding) || !signature(f,1,ctor ? 0 : 1)) return false;
        U input=q.child(f.item,1), result=q.child(f.item,2);
        if (ctor)
            return string(input,binding) && path(result,r.cursor) && lifetime(result,binding);
        if (q.args(input).a!=(advance ? 2u : 1u)) return false;
        return advance ? path(result,r.token) : path(result,47451,2) && lifetime(result,binding);
    }
};
} // namespace token
