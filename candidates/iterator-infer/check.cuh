#pragma once
#include "methods.cuh"

namespace iterator_infer {
struct TokenCheck : Check {
    bool mutated=false;
    MIR_HD Environment env() const { return Environment{*this}; }

    MIR_HD void methodCall(U i) {
        U receiver=child(i,1), self=ty(receiver);
        Selection select{};
#ifdef GPU_LEXER_DATAFLOW
        if (!decision(i,self,select))
#endif
            select=lookup(*this,i,self);
        if (!select.method) { fail(599,child(i,0)); return; }
        if (args(i).count!=1+select.arity || select.arity>2) { fail(61,i); return; }
        target(i).x[4]=select.crate;
        target(i).x[5]=select.method;
        if (self==SharedCursor || self==MutCursor) adjust(receiver,2,0,Cursor);
        if (select.borrow==MutCursor) {
            if (self==Cursor && info[receiver].form==Path) mutablePlace(receiver);
            adjust(receiver,5,2,MutCursor);
        } else borrow(receiver,select.borrow);
        if (!select.crate) subst(i,Erased);
        else switch (select.method) {
        case Next: case token::Nth: case token::Clone: subst(i,TChars); break;
        case AsStr: subst(i,Erased); break;
        case token::Unwrap: case token::UnwrapOr: subst(i,TChar); break;
        case token::IsErr: subst(i,TUnit,TUnit); break;
        default: break;
        }
        set(i,select.result);
        if (select.arity==2) push(child(i,2),select.argument);
    }

    // Associated paths (Cursor::new, Token::new) have no chosen callee.
    // Bind the type qualifier first, then search inherent impls.
    MIR_HD U associated(U fn) {
        auto range=ownerRange(*this,b);
        U name=0, self=0;
        for (U j=range.base; j<range.base+range.size; ++j) {
            if (node(j).parent!=fn) continue;
            if (kind(j,"Ty") && !self) {
                self=env().simple(j);
                set(j,self);
            } else if (kind(j,"PathSegment") && !name) name=node(j).name;
            else return None;
        }
        if (self!=Token && self!=Cursor) return None;
        U result=None;
        for (U j=0; j<l.bodies; ++j) {
            auto f=body(j);
            if (node(f.item).name!=name || s->sig[j].self!=self ||
                !accessible(*this,f.item,fn)) continue;
            if (result!=None) return None;
            result=j;
        }
        if (result!=None) target(fn).x[5]=body(result).def;
        return result;
    }

    // Return true when evaluation has descended into another argument.
    MIR_HD bool apply(U i,U j,U expected) {
        U fn=child(i,0), arg=child(i,1);
        auto callee=node(fn);
        if (!op(fn,"Path") || callee.resolution>1) { fail(95,i); return false; }
        if (!callee.crate) {
            U to=callee.resolution ? find(callee.def) :
                (!j ? associated(fn) : find(target(fn)[5]));
            if (to==None || !s->sig[to].result) { fail(95,fn); return false; }
            auto &sig=s->sig[to];
            auto f=body(to);
            if (args(i).count!=1+f.params) { fail(61,i); return false; }
            if (j<f.params) { push(child(i,j+1),sig.param[j]); return true; }
            U lifetime=sig.self==Cursor ? Erased : 0;
            if (lifetime) subst(fn,lifetime);
            set(fn,intern(12,args(f.item).b,0,f.def,lifetime));
            if (sig.param[0]==RStr) borrow(arg,RStr);
            set(i,sig.result);
            return false;
        }
        if (args(i).count!=2 || callee.resolution!=1) { fail(61,i); return false; }
        U def=callee.def;
        if (callee.crate==token::Xid && (def==token::Start || def==token::Continue)) {
            if (!j) { push(arg,TChar); return true; }
            subst(fn,TChar);
            set(fn,intern(12,0,callee.crate,def,TChar));
            set(i,TBool);
            return false;
        }
        if (callee.crate!=2) { fail(95,i); return false; }
        U first=0, second=0, input=0, result=0;
        bool constructor=false;
        switch (def) {
        case iterator_backend::FromFn:
            if (expected!=OpaqueIterator || info[arg].form!=Lambda) { fail(277,i); return false; }
            if (j) {
                first=Token; second=ty(arg);
                result=intern(11,0,2,iterator_backend::FromFnType,second);
                subst(fn,first,second);
            }
            break;
        case token::Panic: input=RStr; result=TNever; break;
        case Some:
            first=input=expected==OptionToken ? U(Token) : U(TChar);
            result=expected==OptionToken ? U(OptionToken) : U(OptChar);
            constructor=true;
            break;
        case Ok: case Err:
            first=second=input=TUnit;
            result=UnitResult;
            constructor=true;
            break;
        case TryBranch:
            input=first=OptChar;
            result=BranchChar;
            break;
        case FromResidual:
            if (expected!=OptChar) { fail(277,i); return false; }
            first=result=OptChar;
            second=input=NoChar;
            break;
        default: fail(95,fn); return false;
        }
        if (!j) { push(arg,input); return true; }
        if (constructor) {
            target(fn).x[6]=1;
            subst(fn,first,second);
        }
        set(fn,intern(12,0,2,def,first,second));
        set(i,result);
        return false;
    }

    MIR_HD void value(U i,U expected) {
        auto n=node(i);
        if (n.resolution==2 && n.def<l.nodes && info[n.def].binding!=None) {
            U base=n.def;
            if (info[base].body!=info[i].body) {
                if (nested==None || ty(base)!=RStr || base!=child(body(b).item,0)) {
                    fail(95,i); return;
                }
                auto &c=table<Capture>(l.capture)[2*nested];
                if (!c.closure) c={body(nested).def,0,base,4,RStr,RStr,RStr,0,0,
                                   U(args(base).a==2),i,i};
                if (c.base!=base) fail(95,i);
            }
            set(i,ty(base));
        } else if (n.resolution==1 && !n.crate) {
            U index=find(n.def), t=0;
            if (index!=None && equal(text(body(index).kind),"Const")) t=s->sig[index].result;
            else {
                U item=env().recordItem(n.def,t);
                if (!item || args(item).count) { fail(95,i); return; }
            }
            set(i,t);
        } else if (n.resolution==1 && n.crate==2 && n.def==Absent &&
                   (expected==OptionToken || expected==OptChar)) {
            set(i,expected);
            subst(i,expected==OptionToken ? U(Token) : U(TChar));
        } else fail(95,i);
    }

    MIR_HD void beginMove(U i) {
        U cb=find(node(i).aux);
        if (nested!=None || cb==None || body(cb).item!=i || body(cb).params ||
            body(cb).root!=body(b).def || args(i).a!=1 || args(i).b!=2 ||
            args(i).count!=1 || child(i,0)!=body(cb).value) { fail(95,i); return; }
        nested=cb;
        push(body(cb).value,OptionToken);
    }
    MIR_HD void finishMove(U i) {
        auto f=body(nested);
        auto c=Image::capture(2*nested);
        if (!mutated || c.closure!=f.def || !c.mut || ty(f.value)!=OptionToken) {
            fail(277,i); return;
        }
        U fields=intern(8,0,0,0,c.stored);
        U sig=intern(14,2,0,0,TUnit,OptionToken);
        set(i,intern(13,0,0,f.def,FnMutKind,sig,fields));
        nested=None;
    }
    MIR_HD bool construct(U i,U j) {
        auto n=node(i);
        U t=0, item=0;
        if (n.resolution==1 && !n.crate) item=env().recordItem(n.def,t);
        else if (n.resolution==1 && n.crate==2 && n.def==iterator_backend::RangeFrom) t=SliceStart;
        U count=item ? args(item).count : 1;
        if (!t || args(i).count!=count || count>3) { fail(95,i); return false; }
        if (j<count) {
            U arg=child(i,j), field=node(arg).parent;
            if (!kind(field,"ExprField") || node(field).parent!=i) { fail(95,arg); return false; }
            U name=node(field).name;
            U &index=info[field].field;
            U wanted=0;
            if (item) wanted=env().fieldType(item,name,index);
            else if (equal(text(name),"start")) { wanted=Usize; index=0; }
            if (!wanted) { fail(95,field); return false; }
            target(arg).x[8]=index+1;
            for (U k=0; k<j; ++k)
                if (info[node(child(i,k)).parent].field==index) { fail(62,field); return false; }
            push(arg,wanted);
            return true;
        }
        set(i,t);
        return false;
    }
    MIR_HD void member(U i,U receiver) {
        U t=ty(receiver);
        if (t==SharedCursor || t==MutCursor) { adjust(receiver,2,0,Cursor); t=Cursor; }
        if (t!=Cursor && t!=Token) { fail(609,i); return; }
        U recordType=0;
        U item=env().recordItem(type(t).def,recordType);
        if (!item) { fail(609,i); return; }
        set(i,env().fieldType(item,node(i).name,info[i].field));
    }
    MIR_HD void solve(Frame &frame) {
#ifdef GPU_LEXER_DATAFLOW
        if (solved(frame,frame.expected!=OpaqueIterator)) return;
#endif
        U i=frame.site, expected=frame.expected, j=frame.step;
        auto a=args(i);
        U first=a.count ? child(i,0) : 0, second=a.count>1 ? child(i,1) : 0;
        auto form=info[i].form;
        ++frame.step;
        switch (form) {
        case Path: value(i,expected); break;
        case Member:
            if (!j) return push(first);
            member(i,first); break;
        case Record:
            if (construct(i,j)) return;
            break;
        case Method:
            if (a.count<2) { fail(61,i); return; }
            if (!j) return push(second);
            if (j==1) {
                methodCall(i);
                if (failure || a.count>2) return;
            }
            break;
        case Apply:
            if (a.count<2) { fail(61,i); return; }
            if (apply(i,j,expected)) return;
            break;
        case Lambda:
            if (!j) return beginMove(i);
            finishMove(i); break;
        case Ref:
            if (!j) return push(first,a.a==1 ? U(Str) : U(Cursor));
            if (a.a==1 && info[first].form==Index) set(i,RStr);
            else if (a.a==2) { mutablePlace(first); set(i,MutCursor); }
            else fail(95,i);
            break;
        case Index:
            if (!j) return push(first,RStr);
            if (j==1) return push(second,SliceStart);
            borrow(first,RStr);
            target(i).x[4]=2;
            target(i).x[5]=iterator_backend::IndexStr;
            subst(i,Str,SliceStart);
            set(i,Str); break;
        case Set: case Modify:
            if (!j) return push(first);
            if (j==1) return push(second,ty(first));
            if (nested!=None && node(first).resolution==2 &&
                node(first).def==Image::capture(2*nested).base && ty(first)==RStr && form==Set) {
                if (!Image::capture(2*nested).mut) fail(384,i);
                mutated=true;
                borrow(second,RStr);
            } else {
                mutablePlace(first);
                if (ty(first)!=Usize && ty(first)!=TBool && ty(first)!=Base) fail(95,i);
                if (form==Modify && (ty(first)!=Usize ||
                    (info[i].arith!=Add && info[i].arith!=Sub))) fail(95,i);
            }
            set(i,TUnit); break;
        case Let:
            if (!j) return push(second);
            if (j==1) return push(first,ty(second));
            set(i,TBool); break;
        case Tuple:
            if (!a.count) set(i,TUnit);
            else if (a.count==2) {
                if (j<a.count) return push(child(i,j),TChar);
                set(i,CharPair);
            } else if (a.count==3) {
                if (j<a.count) return push(child(i,j),j ? TBool : Usize);
                set(i,StringFlags);
            } else fail(95,i);
            break;
        case Ret:
            if (!a.count && nested==None && s->sig[b].result==TUnit) { set(i,TNever); break; }
            if (!a.count) { fail(95,i); return; }
            if (!j) return push(first,nested==None ? s->sig[b].result : U(OptionToken));
            set(i,TNever); break;
        case Break:
            if (a.a>=l.nodes || info[a.a].form!=Loop || info[a.a].body!=info[i].body) {
                fail(95,i); return;
            }
            if (!j && a.count) return push(first,ty(a.a));
            if (ty(a.a) && !a.count && ty(a.a)!=TUnit) fail(308,i);
            set(a.a,a.count ? ty(first) : U(TUnit)); set(i,TNever); break;
        case Pattern:
            if (op(i,"Binding") && a.count==1 && a.a==1 && node(i).aux==i && expected==TChar) {
                if (!j) return push(first,TChar);
                info[i].binding=i;
                table<Row<5>>(l.binding)[i]={{i,i,0,0,TChar}};
                set(i,TChar);
                break;
            }
            if (op(i,"Tuple") && ((expected==CharPair && a.count==2) ||
                                  (expected==StringFlags && a.count==3))) {
                if (j<a.count) return push(child(i,j),expected==CharPair ? TChar : j ? TBool : Usize);
                set(i,expected);
            } else if (op(i,"Range") && expected==TChar && a.count==2 &&
                       args(first).a==2 && args(second).a==2) {
                set(first,TChar); set(second,TChar); set(i,TChar);
            } else if (op(i,"Expr") && node(first).resolution==1 && !node(first).crate) {
                value(first,expected); expect(first,expected); set(i,expected);
            } else if (op(i,"Struct") && expected==BranchChar && node(i).crate==2 &&
                       (node(i).def==BreakTag || node(i).def==ContinueTag) &&
                       a.count==1 && args(first).count==1 && equal(text(node(first).name),"0")) {
                info[first].field=0;
                if (!j) return push(child(first,0),node(i).def==BreakTag ? U(NoChar) : U(TChar));
                set(i,expected);
            } else { --frame.step; return Check::step(frame); }
            break;
        case Lit:
            if (!a.a && starts(text(node(i).name),"Str(")) set(i,RStr);
            else if (!a.a && contains(text(node(i).name),"Unsigned(usize)")) set(i,Usize);
            else if (a.a==5 && !expected) set(i,Usize);
            else { --frame.step; return Check::step(frame); }
            break;
        case StmtList:
            if (j<a.count) return push(child(i,j),j==a.b ? expected : 0);
            if (a.count>a.b) set(i,site(child(i,a.b)).result);
            else {
                U last=a.count ? child(i,a.count-1) : 0;
                bool diverges=last && info[last].form==Statement && ty(child(last,0))==TNever;
                set(i,diverges ? TNever : TUnit);
            }
            --depth; return;
        case ExprBlock:
            if (!j) return push(first,expected);
            set(i,ty(first)); break;
        default: --frame.step; return Check::step(frame);
        }
        if (expected==OpaqueIterator) {
            if (!ty(i) || !Types{*this}.core(type(ty(i)),iterator_backend::FromFnType)) fail(277,i);
        } else expect(i,expected);
        --depth;
    }
    MIR_HD void analyze() {
        auto f=body(b);
        if (f.root!=f.def) return;
        auto &sig=s->sig[b];
        if (!sig.result) fail(95,f.item);
        if (equal(text(f.kind),"Const")) set(f.item,sig.result);
        for (U j=0; j<f.params && !failure; ++j) parameter(child(f.item,2*j),sig.param[j]);
        push(f.value,sig.result);
        while (depth && !failure) solve(s->frames[b][depth-1]);
        s->failure[b]=failure;
    }
};
} // namespace iterator_infer
