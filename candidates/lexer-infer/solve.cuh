#pragma once
#include "methods.cuh"
#ifdef GPU_LEXER_DATAFLOW
#include "../lexer-dataflow/ready.cuh"
#endif

namespace infer {
// Each HIR owner has a separate inference context, including its closures.
// The explicit stack avoids CUDA recursion. On entry, expected types flow
// down from signatures and surrounding expressions. On return, checked
// types flow up to joins, receivers, generic applications and bindings.
struct Check : Syntax {
    U b, depth, dynamic, nested;
    Tick failure;

    MIR_HD void fail(U code,U i) {
        if (!failure) failure=(Tick(i)<<32)|code;
    }
    MIR_HD U ty(U i) const { return site(i).type; }
    MIR_HD void push(U i,U expected=0) {
        if (depth==MaxDepth) { fail(90,i); return; }
        s->frames[b][depth++]={i,expected,0};
    }
    MIR_HD void set(U i,U t) {
        if (!t) fail(95,i);
        record(i).type=record(i).result=t;
    }
    MIR_HD void subst(U i,U a,U x=0,U y=0,U z=0) {
        auto &r=record(i);
        r.first=TypeArgs*l.types+4*i;
        r.count=!!a+!!x+!!y+!!z;
        params(r.first,a,x,y,z);
    }
    MIR_HD U intern(U tag,U aux,U crate,U def,U a=0,U x=0,U y=0,U z=0) {
        U first=FirstDynamic+TypeSlots*b;
        U values[]={a,x,y,z};
        U count=!!a+!!x+!!y+!!z;
        for (U j=first; j<first+dynamic; ++j) {
            auto t=type(j);
            if (t.tag!=tag || t.aux!=aux || t.crate!=crate || t.def!=def || t.count!=count) continue;
            U k=0;
            while (k<count) {
                auto p=param(t.first+k);
                if ((p[0]==2 ? Erased : p[1])!=values[k]) break;
                ++k;
            }
            if (k==count) return j;
        }
        if (dynamic==TypeSlots) { fail(90,body(b).item); return 0; }
        U id=first+dynamic++;
        define(id,tag,aux,crate,def,a,x,y,z);
        return id;
    }
    MIR_HD void adjust(U i,U kind,U aux,U to) {
        if (info[i].firstAdjust==None) info[i].firstAdjust=0;
        U j=info[i].firstAdjust++;
        if (j>=SiteAdjustments) { fail(95,i); return; }
        pending[SiteAdjustments*i+j]={i,kind,aux,to,0,0};
        record(i).result=to;
        ++s->adjustments[b];
    }
    MIR_HD void borrow(U i,U to) {
        if (!to) return;
        if (ty(i)==MChars) adjust(i,2,0,TChars);
        if (ty(i)==RStr) adjust(i,2,0,Str);
        adjust(i,5,to==MChars ? 2 : 0,to);
    }
    MIR_HD void expect(U i,U t) {
        if (!t || ty(i)==t) return;
        if (ty(i)==TNever) adjust(i,1,0,t);
        else fail(308,i);
    }
#ifdef GPU_LEXER_DATAFLOW
    // Ordered effects (captures, interning, coercions and diagnostics) stay
    // with the owner. Commit independent solutions only at the demand site.
    MIR_HD bool solved(const Frame &frame,bool allow=true) {
        if (frame.step || !ready) return false;
        ++ready->progress;
        if (!allow) return false;
        U i=frame.site;
        auto &answer=(*ready)[i];
        if (!answer.type) return false;
        ++ready->leaves;
        set(i,answer.type);
        expect(i,frame.expected);
        --depth;
        return true;
    }
    MIR_HD bool decision(U i,U self,Selection &chosen) {
        if (!ready || !self || (*ready)[i].receiver!=self) return false;
        chosen=(*ready)[i].selected;
        ++ready->methods;
        return true;
    }
#endif
    MIR_HD void bind(U i,U t) {
        if (node(i).aux!=i || (args(i).a!=1 && args(i).a!=2) || args(i).count) {
            fail(95,i); return;
        }
        set(i,t);
        info[i].binding=i;
        table<Row<5>>(l.binding)[i]={{i,i,0,U(args(i).a==2),t}};
    }
    MIR_HD void parameter(U i,U t) {
        if (!op(i,"Binding")) { fail(95,i); return; }
        bind(i,t);
        set(node(i).parent,t);
    }

    // Only shared, unprojected upvars can be represented in the native
    // environment. Reject a mutable use and any unmodelled place type.
    MIR_HD void capture(U i,U base) {
        if (nested==None) { fail(95,i); return; }
        U t=ty(base), stored=t==TChars ? RChars : t==RStr ? RRStr : t==U32 ? RU32 : Unknown;
        if (!stored) { fail(95,i); return; }
        auto slots=table<Capture>(l.capture)+2*nested;
        for (U j=0; j<2; ++j) {
            if (slots[j].base==base) return;
            if (slots[j].closure) continue;
            // Capturing the root of a shared-reference deref truncates
            // the path, retaining the cause site for diagnostics.
            slots[j]={body(nested).def,j,base,1,t,t,stored,0,0,U(args(base).a==2),
                      t==RStr ? None : i,i};
            return;
        }
        fail(95,i);
    }
    MIR_HD void path(U i) {
        auto n=node(i);
        if (n.resolution==2 && n.def<l.nodes && info[n.def].binding!=None) {
            if (info[n.def].body!=info[i].body) capture(i,n.def);
            set(i,ty(n.def));
        } else if (n.resolution==1 && !n.crate) set(i,variant(n.def));
        else fail(95,i);
    }
    MIR_HD void enterClosure(U i) {
        U p=info[i].parent;
        U method=target(p)[5];
        U j=find(node(i).aux);
        if (nested!=None || j==None || body(j).item!=i || body(j).root!=body(b).def ||
            args(i).a!=1 || args(i).b!=1 || (method!=MapErr && method!=OkOrElse)) {
            fail(95,i); return;
        }
        nested=j;
        auto f=body(j);
        if (f.params!=U(method==MapErr)) { fail(593,i); return; }
        if (f.params) {
            U t=errorType(ty(child(p,1)));
            if (t!=Error) { fail(95,i); return; }
            parameter(child(i,0),t);
            auto o=ownerRange(*this,b);
            for (U k=i+1; k<o.base+o.size; ++k)
                if (node(k).parent==i && kind(k,"Ty") && op(k,"Infer")) set(k,t);
        }
    }
    MIR_HD void leaveClosure(U i) {
        auto f=body(nested);
        auto slots=table<Capture>(l.capture)+2*nested;
        U env=intern(8,0,0,0,slots[0].stored,slots[1].stored);
        U signature=intern(14,2,0,0,f.params ? ErrorArgs : TUnit,ty(f.value));
        // A shared-use closure implements Fn, hence also the required
        // FnOnce. rustc encodes Fn's closure kind by the i32 type.
        set(i,intern(13,0,0,f.def,I32,signature,env));
        nested=None;
    }
    MIR_HD void selectMethod(U i) {
        auto receiver=child(i,1);
        Selection found{};
#ifdef GPU_LEXER_DATAFLOW
        if (!decision(i,ty(receiver),found))
#endif
            found=resolve(*this,i,ty(receiver));
        if (!found.method) { fail(599,child(i,0)); return; }
        if (args(i).count!=1+found.arity || found.arity>2) { fail(61,child(i,0)); return; }
        target(i).x[4]=found.crate;
        target(i).x[5]=found.method;
        borrow(receiver,found.borrow);
        if (found.result) set(i,found.result);
        if (found.arity==2) push(child(i,2),found.argument);
    }
    MIR_HD void finishMethod(U i) {
        if (!target(i)[4]) return;
        U self=ty(child(i,1)), item=payload(self);
        switch (target(i)[5]) {
        case Next: subst(i,TChars); break;
        case AsStr: subst(i,Erased); break;
        case IsSome: subst(i,item); break;
        case OkOr: {
            U e=ty(child(i,2));
            set(i,resultOf(item,e));
            subst(i,item,e);
            break;
        }
        case OkOrElse: case MapErr: {
            U c=child(i,2);
            if (info[c].form!=Lambda) { fail(277,c); return; }
            U e=ty(child(c,args(c).count-1));
            set(i,resultOf(item,e));
            if (target(i)[5]==MapErr) subst(i,item,errorType(self),e,ty(c));
            else subst(i,item,e,ty(c));
            break;
        }
        default: break;
        }
    }

    MIR_HD U input(U i,U j,U expected) {
        auto n=node(child(i,0));
        if (n.resolution!=1) { fail(95,i); return 0; }
        if (!n.crate) {
            U to=find(n.def);
            if (to==None || !s->sig[to].result) { fail(95,i); return 0; }
            if (args(i).count!=1+body(to).params) { fail(61,i); return 0; }
            return s->sig[to].param[j];
        }
        if (n.crate!=2 || args(i).count!=2) { fail(95,i); return 0; }
        switch (n.def) {
        case FromU32: return U32;
        case Some: return payload(expected);
        case Ok: return payload(expected);
        case Err: return errorType(expected);
        case TryBranch: return Unknown;
        case FromResidual: return Residual;
        default: fail(95,i); return 0;
        }
    }
    MIR_HD void call(U i,U expected) {
        U fn=child(i,0), arg=child(i,1);
        auto n=node(fn);
        if (!n.crate) {
            U to=find(n.def);
            auto f=body(to);
            set(fn,intern(12,args(f.item).b,0,f.def));
            for (U j=0; j<f.params; ++j)
                if (s->sig[to].param[j]==MChars) borrow(child(i,j+1),MChars);
            set(i,s->sig[to].result);
            return;
        }
        U a=ty(arg), x=0, y=0, result=0;
        switch (n.def) {
        case FromU32: result=OptChar; break;
        case Some: x=a; result=x==TChar ? OptChar : x==U32 ? OptNum : Unknown; break;
        case Ok: case Err:
            x=n.def==Ok ? a : payload(expected);
            y=n.def==Err ? a : errorType(expected);
            result=resultOf(x,y);
            break;
        case TryBranch:
            // impl 13368: Result<T,E> -> ControlFlow<Result<!,E>,T>
            x=a;
            if (a==ResultChar) result=FlowChar;
            if (a==ResultNum) result=FlowNum;
            break;
        case FromResidual:
            // impl 13375 requires F: From<E>. Only the reflexive blanket
            // implementation is available in this closed type universe.
            x=expected; y=a;
            if (a==Residual && errorType(expected)==Error) result=expected;
            break;
        default: break;
        }
        if (!result) { fail(277,i); return; }
        if (n.def==Ok || n.def==Err || n.def==Some) {
            target(fn).x[6]=1;
            subst(fn,x,y);
        }
        set(fn,intern(12,0,2,n.def,x,y));
        set(i,result);
    }
    MIR_HD void pattern(U i,U expected) {
        auto n=node(i);
        if (!expected) { fail(95,i); return; }
        if (op(i,"Binding")) { bind(i,expected); return; }
        set(i,expected);
        if (op(i,"Wild") || op(i,"Or")) return;
        if (op(i,"Expr") && args(i).count==1) {
            U j=child(i,0);
            auto v=node(j);
            if (args(j).a==2) set(j,TChar);
            else if (v.resolution==1 && !v.crate) set(j,variant(v.def));
            else if (v.resolution==1 && v.crate==2 && v.def==Absent && expected==OptChar) {
                set(j,expected); subst(j,payload(expected));
            } else { fail(95,j); return; }
            expect(j,expected);
            return;
        }
        if (n.resolution==1 && n.crate==2 && args(i).count==1) {
            if (op(i,"TupleStruct") && n.def==Some && expected==OptChar) {
                subst(i,payload(expected));
                push(child(i,0),payload(expected));
                return;
            }
            if (op(i,"Struct") && (n.def==ContinueTag || n.def==BreakTag) &&
                (expected==FlowChar || expected==FlowNum)) {
                U field=child(i,0);
                if (args(field).count==1 && equal(text(node(field).name),"0")) {
                    info[field].field=0;
                    push(child(field,0),n.def==BreakTag ? Residual : payload(expected));
                    return;
                }
            }
        }
        fail(95,i);
    }
    MIR_HD void binary(U i,U left,U right) {
        U a=ty(left), op=info[i].arith;
        if (a==OptChar && op==Ne) {
            // impl 12248 lifts char: PartialEq through Option.
            target(i).x[4]=2; target(i).x[5]=Unequal;
            subst(i,a,a);
            borrow(left,ROptChar); borrow(right,ROptChar);
            set(i,TBool);
            return;
        }
        bool number=a==I32 || a==U32 || a==Usize;
        if (number && (op==Add || op==Sub || op==Mul)) set(i,a);
        else if ((number || a==TChar) && (op==Le || op==Gt || op==Eq || op==Ne)) set(i,TBool);
        else if (a==TBool && (op==And || op==Or)) set(i,TBool);
        else fail(277,i);
    }
    MIR_HD void join(U i,U start,U expected) {
        U result=expected;
        bool match=info[i].form==Match;
        for (U j=start; j<args(i).count; ++j) {
            U arm=child(i,j);
            U branch=match ? child(arm,args(arm).count-1) : arm;
            if (ty(branch)!=TNever) {
                if (result && result!=ty(branch)) fail(308,branch);
                result=ty(branch);
            }
        }
        if (!expected && result) {
            for (U j=start; j<args(i).count; ++j) {
                U arm=child(i,j);
                expect(match ? child(arm,args(arm).count-1) : arm,result);
            }
        }
        set(i,result ? result : TNever);
    }
    MIR_HD void mutablePlace(U i) {
        auto n=node(i);
        if (n.resolution!=2 || n.def>=l.nodes || args(n.def).a!=2 ||
            info[i].body!=info[n.def].body) fail(596,i);
    }

    MIR_HD void step(Frame &frame) {
        U i=frame.site, expected=frame.expected, j=frame.step++;
        Form form=info[i].form;
        auto a=args(i);
        U first=a.count ? child(i,0) : 0;
        U second=a.count>1 ? child(i,1) : 0;
        switch (form) {
        case ExprBlock:
            if (!j) return push(first,expected);
            set(i,ty(first)); break;
        case StmtList:
            if (j<a.count) return push(child(i,j),j==a.b ? expected : 0);
            if (a.count>a.b) set(i,ty(child(i,a.b)));
            else {
                U last=a.count ? child(i,a.count-1) : 0;
                bool diverges=last && info[last].form==Statement && ty(child(last,0))==TNever;
                set(i,diverges ? TNever : TUnit);
            }
            // A diverging block coerces at its wrapping expression.
            --depth; return;
        case Statement:
            if (!j) return push(first,op(i,"Expr") ? TUnit : Unknown);
            --depth; return;
        case Local:
            if (!a.a || a.count<2 || a.count>3) { fail(95,i); return; }
            if (!j) {
                U declared=a.b ? written(child(i,2)) : Unknown;
                if (a.b) set(child(i,2),declared);
                return push(second,declared);
            }
            if (j==1) {
                set(node(first).parent,ty(second));
                return push(first,ty(second));
            }
            --depth; return;
        case Match:
            if (j<a.count) return push(child(i,j),j ? expected : 0);
            join(i,1,expected); break;
        case Arm:
            if (!j) return push(first,ty(child(info[i].parent,0)));
            if (j<a.count) return push(child(i,j),j+1==a.count ? expected : TBool);
            --depth; return;
        case Pattern:
            if (op(i,"Or") && j<a.count) return push(child(i,j),expected);
            if (!j || op(i,"Or")) pattern(i,expected);
            if (!failure && s->frames[b][depth-1].site!=i) return;
            --depth; return;
        case If:
            if (j<a.count) return push(child(i,j),!j ? TBool : a.count==2 ? TUnit : expected);
            if (a.count==2) set(i,TUnit);
            else join(i,1,expected);
            break;
        case Ret:
            if (nested!=None || !a.count) { fail(95,i); return; }
            if (!j) return push(first,s->sig[b].result);
            set(i,TNever); break;
        case Loop:
            if (!j) return push(first,TUnit);
            if (!ty(i)) set(i,TNever);
            break;
        case Break:
            if (a.a>=l.nodes || !a.count) { fail(95,i); return; }
            if (!j) return push(first,ty(a.a));
            set(a.a,ty(first)); set(i,TNever); break;
        case Continue: set(i,TNever); break;
        case Lit:
            if (a.a==1) set(i,TBool);
            else if (a.a==2) set(i,TChar);
            else if (a.a==3) set(i,U32);
            else if (a.a==5) set(i,expected==U32 || expected==Usize ? expected : I32);
            else fail(95,i);
            break;
        case Path: path(i); break;
        case Method:
            if (!j) {
                if (a.count<2) { fail(61,i); return; }
                return push(second);
            }
            if (j==1) {
                selectMethod(i);
                if (failure || a.count>2) return;
            }
            finishMethod(i); break;
        case Apply:
            if (a.count<2) { fail(61,i); return; }
            if (j+1<a.count) return push(child(i,j+1),input(i,j,expected));
            call(i,expected); break;
        case Ref:
            if (a.a!=2) { fail(95,i); return; }
            if (!j) return push(first,TChars);
            mutablePlace(first);
            set(i,MChars); break;
        case UnaryExpr:
            if (info[i].arith!=Not) { fail(95,i); return; }
            if (!j) return push(first,TBool);
            set(i,TBool); break;
        case BinaryExpr:
            if (!j) return push(first);
            if (j==1) return push(second,ty(first));
            binary(i,first,second); break;
        case Set: case Modify:
            if (!j) return push(first);
            if (j==1) return push(second,ty(first));
            mutablePlace(first);
            if (ty(first)!=I32 && ty(first)!=U32) fail(95,i);
            set(i,TUnit); break;
        case Convert: {
            if (!j) return push(first);
            U t=written(second);
            if (!(ty(first)==U32 && (t==U8 || t==U32)) && !(ty(first)==U8 && t==TChar)) fail(605,i);
            set(second,t); set(i,t); break;
        }
        case Tuple:
            if (a.count!=2) { fail(95,i); return; }
            if (j<2) return push(child(i,j),j ? Error : Usize);
            set(i,OffsetError); break;
        case Lambda:
            if (!j) {
                enterClosure(i);
                if (!failure) push(body(nested).value);
                return;
            }
            leaveClosure(i); break;
        default: fail(95,i); return;
        }
        expect(i,expected);
        --depth;
    }
    MIR_HD void run() {
        auto f=body(b);
        if (f.root!=f.def) return;
        auto &sig=s->sig[b];
        if (!sig.result) fail(95,f.item);
        for (U j=0; j<f.params && !failure; ++j) parameter(child(f.item,2*j),sig.param[j]);
        push(f.value,sig.result);
        while (depth && !failure) step(s->frames[b][depth-1]);
        s->failure[b]=failure;
    }
};
} // namespace infer
