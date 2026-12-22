#pragma once
#include "../iterator-infer/check.cuh"

namespace lexer_resolved {
using infer::Syntax;
using infer::U;

// Built-in derives of the pinned lexer. QIN4 supplies resolved traits,
// impl self paths, constructor declarations and untyped method bodies.
// Core's small Formatter vocabulary uses associated paths, so it is absent
// from the receiver-method candidates supplied by QIN4.
namespace derive {
using namespace infer;

enum Trait : U {
    Clone=3788, EqTrait=3883, Ord=3936, Debug=14206, PartialEq=30976, PartialOrd=31047
};
enum CoreItem : U {
    UnreachableFn=2408, Discriminant=2537, AssertClone=3797, AssertEq=3887, Cmp=3937,
    FmtAlias=14111, Formatter=14175, Write=14250, Fields1=14265, Fields2=14267,
    Fields3=14269, WriteEnum=14277, EqualFn=30978, Ordering=30986, EqualValue=30991,
    Option=44817, Result=45239, FmtError=46475
};
enum Ty : U {
    Isize=iterator_infer::EndTypes, Order, OptionalOrder, Format, MutFormat,
    FormatError, FormatResult, DynDebug, RefDebug
};
static_assert(RefDebug<iterator_infer::EndTypes+64);

MIR_HD inline U trait(Syntax q, U b) {
    auto f=q.body(b);
    if (!q.kind(f.item,"ImplItem") || f.root!=f.def) return 0;
    auto impl=q.node(q.node(f.item).parent);
    return impl.resolution==1 && impl.crate==2 ? impl.def : 0;
}

struct Method : Check {
    Signature sig{};
    U item=0, traitId=0;

    MIR_HD const char *name(U i) const { return text(node(i).name); }
    MIR_HD U shared(U t) { return intern(9,0,0,0,Erased,t); }
    MIR_HD U referent(U t) const {
        if (!t) return 0;
        auto r=type(t);
        return r.tag==9 && r.count==2 ? param(r.first+1)[1] : 0;
    }
    MIR_HD U generic(U path) const {
        U term=0;
        for (U j=0; j<p[5]; ++j) {
            auto a=arguments()+3*j;
            if (node(a[0]).parent!=path || a[2]!=2) continue;
            if (term) return 0;
            term=a[1];
        }
        return term;
    }
    MIR_HD bool corePath(U i,U def) const {
        auto n=node(i);
        return n.resolution==1 && n.crate==2 && n.def==def;
    }
    MIR_HD bool selfPath(U i) const {
        auto n=node(i);
        return n.resolution==4 && !n.crate && n.def==body(b).parent;
    }
    // Obligations reduce to primitive impls, forwarding shared references,
    // or a local trait impl on exactly the selected ADT. Never read a
    // sibling's partially inferred signature.
    MIR_HD bool implements(U t,U required) const {
        if (required==Debug || required==PartialEq) {
            U inner=referent(t);
            if (inner) t=inner;
        }
        if (t==TBool || t==Usize || t==Isize) return true;
        if (!t || type(t).crate || type(t).tag!=11) return false;
        U def=type(t).def;
        // A fieldless enum implements Eq without an assertion method.
        // Look up impl declarations rather than their optional bodies.
        for (U j=0; j<l.owners; ++j) {
            auto impl=node(owner(j).base);
            if (impl.resolution!=1 || impl.crate!=2 || impl.def!=required || impl.aux>=l.nodes)
                continue;
            auto n=node(impl.aux);
            if (n.resolution==1 && !n.crate && n.def==def) return true;
        }
        return false;
    }

    MIR_HD bool signature() {
        auto f=body(b);
        auto impl=node(node(f.item).parent);
        traitId=trait(*this,b);
        if (!traitId || impl.owner!=f.parent || impl.aux>=l.nodes) return false;
        auto self=node(impl.aux);
        if (self.resolution!=1 || self.crate) return false;
        sig.self=enumType(self.def);
        if (!sig.self) sig.self=iterator_infer::Environment{*this}.local(self.def);
        if (!sig.self) return false;
        for (U j=0; j<l.owners; ++j) if (owner(j).def==self.def) item=owner(j).base;
        if (!item || !kind(item,"Item") || args(item).a!=2) return false;
        U arity=(traitId==Clone || traitId==EqTrait) ? 1 : 2;
        if (f.params!=arity || args(f.item).count<=2*arity) return false;
        for (U j=0; j<arity; ++j) {
            U ref=child(f.item,2*j+1);
            if (!op(ref,"Ref") || args(ref).count!=2) return false;
            U t=child(ref,1);
            if (j && traitId==Debug) {
                if (args(ref).a!=2 || !corePath(t,Formatter)) return false;
                sig.param[j]=MutFormat;
            } else {
                if (args(ref).a!=1 || !selfPath(t)) return false;
                sig.param[j]=shared(sig.self);
            }
        }
        U out=child(f.item,2*arity);
        auto method=name(f.item);
        switch (traitId) {
        case Clone:
            sig.result=sig.self;
            return equal(method,"clone") && selfPath(out);
        case Debug:
            sig.result=FormatResult;
            return equal(method,"fmt") && corePath(out,FmtAlias);
        case PartialEq:
            sig.result=TBool;
            return equal(method,"eq") && leaf(out)==TBool;
        case EqTrait:
            sig.result=TUnit;
            return equal(method,"assert_fields_are_eq") && op(out,"Elided");
        case PartialOrd:
            sig.result=OptionalOrder;
            return equal(method,"partial_cmp") && corePath(out,Option) && corePath(generic(out),Ordering);
        case Ord:
            sig.result=Order;
            return equal(method,"cmp") && corePath(out,Ordering);
        default: return false;
        }
    }

    // Qualified Ty and PathSegment nodes are HIR children but do not
    // appear in the ordered expression operands. Resolve Self::Variant
    // and Formatter::method by the qualifier and its member name.
    MIR_HD const char *member(U path,U qualifier) {
        U tyNode=0, segment=0;
#ifdef GPU_LEXER_DATAFLOW
        if (ready) {
            auto index=(*ready)[path].path;
            tyNode=index.qualifier;
            segment=index.segment;
        } else
#endif
        {
            auto range=ownerRange(*this,b);
            for (U j=range.base; j<range.base+range.size; ++j) {
                if (node(j).parent!=path) continue;
                if (kind(j,"Ty")) tyNode=j;
                if (kind(j,"PathSegment")) segment=j;
            }
        }
        if (!tyNode || !segment ||
            (qualifier==Format ? !corePath(tyNode,Formatter) : !selfPath(tyNode))) {
            fail(95,path); return "";
        }
        set(tyNode,qualifier);
        return name(segment);
    }
    MIR_HD U constructor(U path,bool fields) {
        auto n=node(path);
        const char *variant=n.resolution ? nullptr : member(path,sig.self);
        for (U j=0; j<args(item).count; ++j) {
            U i=child(item,j);
            auto v=args(i);
            U def=fields ? v.b : v.c;
            if (def==None || (fields ? v.a!=3 : v.a!=1)) continue;
            if (variant) {
                if (!equal(variant,name(i))) continue;
                target(path).x[5]=def;
            } else if (n.resolution!=1 || n.crate || n.def!=def) continue;
            set(path,sig.self);
            return i;
        }
        fail(95,path); return 0;
    }

    // A non-reference pattern on &Self implicitly dereferences Self.
    // Its fields inherit by-reference binding mode.
    MIR_HD void variantPattern(U i,U input) {
        if (input!=sig.param[0]) { fail(308,i); return; }
        info[i].derefs=1;
        set(i,sig.self);
        if (op(i,"Expr") && args(i).count==1) {
            constructor(child(i,0),false);
            return;
        }
        if (!op(i,"Struct")) { fail(95,i); return; }
        U v=constructor(i,true);
        if (!v || args(v).count!=args(i).count) { fail(95,i); return; }
        U used=0;
        for (U j=0; j<args(i).count; ++j) {
            U field=child(i,j), index=None;
            U t=iterator_infer::Environment{*this}.fieldType(v,node(field).name,index);
            if (!t || index>=32 || (used&(1u<<index)) || args(field).count!=1) {
                fail(95,field); return;
            }
            used|=1u<<index;
            info[field].field=index;
            U local=child(field,0);
            if (!op(local,"Binding") || args(local).a!=1) { fail(95,local); return; }
            bind(local,shared(t));
            table<Row<5>>(l.binding)[local].x[2]=1;
        }
    }

    MIR_HD void assertion(U i) {
        if (args(i).count!=2 || args(i).a || !args(i).b) { fail(95,i); return; }
        U pattern=child(i,0), annotation=child(i,1);
        U def=traitId==Clone ? AssertClone : AssertEq;
        if ((traitId!=Clone && traitId!=EqTrait) || !corePath(annotation,def) ||
            !op(pattern,"Wild")) { fail(95,i); return; }
        U arg=generic(annotation);
        U t=iterator_infer::Environment{*this}.simple(arg);
        if (!implements(t,traitId)) { fail(277,annotation); return; }
        U applied=intern(11,0,2,def,t);
        set(arg,t); set(annotation,applied); set(pattern,applied);
        set(node(pattern).parent,applied);
    }
    MIR_HD void reborrow(U i) {
        U t=ty(i), place=referent(t);
        if (!place) { fail(308,i); return; }
        adjust(i,2,0,place);
        adjust(i,5,type(t).aux ? 2 : 0,t);
    }

    MIR_HD void formatter(U i,U fn,U arity) {
        auto label=member(fn,Format);
        U def=0, fields=0;
        if (equal(label,"write_str")) def=Write;
        else if (equal(label,"debug_c_like_enum_write_str")) def=WriteEnum;
        else if (equal(label,"debug_struct_field1_finish")) { def=Fields1; fields=1; }
        else if (equal(label,"debug_struct_field2_finish")) { def=Fields2; fields=2; }
        else if (equal(label,"debug_struct_field3_finish")) { def=Fields3; fields=3; }
        if (!def || arity!=2+fields+(def==WriteEnum)) { fail(61,fn); return; }
        U formatter=child(i,1), textArg=child(i,2);
        if (ty(formatter)!=MutFormat || ty(textArg)!=RStr) { fail(308,i); return; }
        reborrow(formatter);
        // The &str argument is a coercion site. When it is a match,
        // rustc performs the reborrow on each producing arm.
        if (info[textArg].form==Match) {
            for (U j=1; j<args(textArg).count; ++j) {
                U arm=child(textArg,j);
                reborrow(child(arm,args(arm).count-1));
            }
        } else reborrow(textArg);
        if (def==WriteEnum) expect(child(i,3),Usize);
        for (U j=0; j<fields; ++j) {
            U arg=child(i,3+j);
            if (!implements(referent(ty(arg)),Debug)) { fail(277,arg); return; }
            reborrow(arg);
            adjust(arg,8,8,RefDebug); // unsize &T to &dyn Debug
        }
        target(fn).x[4]=2; target(fn).x[5]=def;
        subst(fn,Erased);
        set(fn,intern(12,2+fields,2,def,Erased));
        set(i,FormatResult);
    }

    MIR_HD void apply(U i,U fn,U arity) {
        auto n=node(fn);
        if (!n.resolution) { formatter(i,fn,arity); return; }
        if (n.resolution!=1 || n.crate!=2) { fail(95,fn); return; }
        U arg=arity ? child(i,1) : 0;
        U value=referent(ty(arg)), result=0, genericTy=0, regions=0;
        if (n.def==Discriminant && arity==1 && value==sig.self) {
            genericTy=value; result=Isize; regions=1;
            reborrow(arg);
        } else if (n.def==Cmp && arity==2 && ty(arg)==ty(child(i,2))) {
            if (!implements(value,Ord)) { fail(277,fn); return; }
            genericTy=value; result=Order; regions=2;
            reborrow(arg); reborrow(child(i,2));
        } else if (n.def==Some && arity==1 && ty(arg)==Order) {
            target(fn).x[6]=1; // value constructor lowers to an aggregate
            genericTy=Order; result=OptionalOrder;
        } else if (n.def==UnreachableFn && !arity) {
            result=TNever;
        } else { fail(95,i); return; }
        if (genericTy) subst(fn,genericTy);
        set(fn,intern(12,regions,2,n.def,genericTy));
        set(i,result);
    }
    MIR_HD void equality(U i,U lhs,U rhs) {
        U t=ty(lhs);
        if (t!=Isize) {
            if (!referent(t) || !implements(t,PartialEq)) { fail(277,i); return; }
            target(i).x[4]=2; target(i).x[5]=EqualFn;
            subst(i,t,t);
            U ref=shared(t);
            adjust(lhs,5,0,ref); adjust(rhs,5,0,ref);
        }
        set(i,TBool);
    }

    MIR_HD void solve(Frame &frame) {
#ifdef GPU_LEXER_DATAFLOW
        if (solved(frame)) return;
#endif
        U i=frame.site, expected=frame.expected, j=frame.step++;
        auto a=args(i);
        U first=a.count ? child(i,0) : 0;
        U second=a.count>1 ? child(i,1) : 0;
        switch (info[i].form) {
        case StmtList:
            if (j<a.count) return push(child(i,j),j==a.b ? expected : 0);
            // A never-typed tail is coerced before forming the block type.
            set(i,a.b<a.count ? site(child(i,a.b)).result : U(TUnit));
            --depth; return;
        case lir::Local: assertion(i); --depth; return;
        case Apply:
            if (!a.count || !op(first,"Path")) { fail(95,i); return; }
            if (j+1<a.count) return push(child(i,j+1));
            apply(i,first,a.count-1); break;
        case Pattern:
            if (op(i,"Wild")) set(i,expected);
            else if (op(i,"Binding")) bind(i,expected);
            else if (op(i,"Tuple") && expected && type(expected).tag==8 && type(expected).count==a.count) {
                if (j<a.count) return push(child(i,j),param(type(expected).first+j)[1]);
                set(i,expected);
            } else if (op(i,"Expr") && expected==Order && corePath(first,EqualValue)) {
                set(first,Order); set(i,Order);
            } else variantPattern(i,expected);
            --depth; return;
        case Path:
            if (corePath(i,EqualValue)) set(i,Order);
            else path(i);
            break;
        case Tuple:
            if (a.count!=2) { fail(95,i); return; }
            if (j<a.count) return push(child(i,j));
            set(i,intern(8,0,0,0,ty(first),ty(second))); break;
        case Ref:
            if (a.a!=1 || a.count!=1) { fail(95,i); return; }
            if (!j) return push(first);
            set(i,shared(ty(first))); break;
        case UnaryExpr:
            if (!equal(name(i),"Deref")) { fail(95,i); return; }
            if (!j) return push(first);
            set(i,referent(ty(first))); break;
        case BinaryExpr:
            if (!j) return push(first);
            if (j==1) return push(second,ty(first));
            if (info[i].arith==Eq) equality(i,first,second);
            else binary(i,first,second);
            break;
        case Lit:
            if (starts(name(i),"Str(")) set(i,RStr);
            else if (starts(name(i),"Int(")) set(i,Usize);
            else if (a.a==1) set(i,TBool);
            else fail(95,i);
            break;
        default: --frame.step; return Check::step(frame);
        }
        expect(i,expected);
        --depth;
    }
    MIR_HD void analyze() {
        auto f=body(b);
        if (!signature()) fail(95,f.item);
        for (U j=0; j<f.params && !failure; ++j) parameter(child(f.item,2*j),sig.param[j]);
        push(f.value,sig.result);
        while (depth && !failure) solve(s->frames[b][depth-1]);
        s->failure[b]=failure;
    }
};
} // namespace derive

MIR_HD inline bool generated(Syntax q,U b) { return derive::trait(q,b)!=0; }
MIR_HD inline void loadDerives(Syntax q) {
    using namespace derive;
    q.define(Isize,3);
    q.define(Order,11,0,2,Ordering);
    q.define(OptionalOrder,11,0,2,Option,Order);
    q.define(Format,11,0,2,Formatter,infer::Erased);
    q.define(MutFormat,9,1,0,0,infer::Erased,Format);
    q.define(FormatError,11,0,2,FmtError);
    q.define(FormatResult,11,0,2,Result,infer::TUnit,FormatError);
    q.define(DynDebug,17,0,2,Debug,infer::Erased);
    q.define(RefDebug,9,0,0,0,infer::Erased,DynDebug);
}
MIR_HD inline void inferDerived(Syntax q,U b) {
    derive::Method{{q,b,0,0,infer::None,0}}.analyze();
}
} // namespace lexer_resolved
