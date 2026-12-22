#pragma once
#include "escape-declarations.cuh"

namespace lexer_resolved {
struct EscapeCheck : Check {
    MIR_HD void selected(U site,U crate,U def) {
        target(site).x[4]=crate;
        target(site).x[5]=def;
    }

    // Choose a matching declaration after inferring the receiver. Resolve
    // inherited Option and Result methods only when their input agrees.
    MIR_HD void extraMethod(U i,U self,U method,U owner,U arity,U generics,U result) {
        if (args(i).count!=arity+1) { fail(61,i); return; }
        U name=node(child(i,0)).name;
        U count=0;
        for (U j=0;j<*suffix();++j) {
            auto c=candidate(j);
            if (c.name==name && c.crate==2 && c.method==method && c.owner==owner &&
                c.generics==generics && visible(i,c) && contains(text(c.path),text(name)) &&
                starts(text(c.signature),"Binder { value: fn(")) ++count;
        }
        if (count!=1 || ty(child(i,1))!=self) { fail(599,i); return; }
        selected(i,2,method);
        set(i,result);
    }
    MIR_HD void method(U i,U j) {
        U receiver=child(i,1), self=ty(receiver);
        U arg=args(i).count>2 ? child(i,2) : 0;
        auto name=text(node(child(i,0)).name);
        if (j>1) {
            switch (target(i)[5]) {
            case callbacks::Map:
                subst(i,TChar,Error,U8,ty(arg)); return;
            case callbacks::Position: subst(i,BytesIter,ty(arg)); return;
            case callbacks::UnwrapOr: subst(i,Usize); return;
            case callbacks::Find: subst(i,TChar); return;
            case callbacks::StartsWith: subst(i,RStr); return;
            case MapErr:
                if (self==ByteResult) {
                    if (info[arg].form!=Lambda || ty(child(arg,args(arg).count-1))!=OffsetError)
                        fail(277,arg);
                    subst(i,U8,Error,OffsetError,ty(arg));
                    return;
                }
            }
            return finishMethod(i);
        }
        if (self==ResultChar && equal(name,"map")) {
            extraMethod(i,self,callbacks::Map,13198,2,4,ByteResult);
            U callee=find(node(arg).def);
            if (callee==None || node(arg).resolution!=1 || node(arg).crate ||
                body(callee).params!=1 || s->sig[callee].param[0]!=TChar || s->sig[callee].result!=U8)
                { fail(277,i); return; }
            set(arg,intern(12,0,0,node(arg).def));
            subst(i,TChar,Error,U8,ty(arg));
        } else if (self==ByteResult && equal(name,"map_err")) {
            extraMethod(i,self,MapErr,13198,2,4,ByteLocated);
            push(arg);
        } else if (self==TChar && equal(name,"len_utf8")) {
            extraMethod(i,self,callbacks::LenUtf8,7103,1,0,Usize);
        } else if (self==TChars && equal(name,"clone")) {
            extraMethod(i,self,callbacks::Clone,3788,1,1,TChars);
            borrow(receiver,RChars); subst(i,TChars);
        } else if (self==TChars && equal(name,"next")) {
            if (info[receiver].form==Path) mutablePlace(receiver);
            extraMethod(i,self,Next,11307,1,1,OptChar);
            borrow(receiver,MChars); subst(i,TChars);
        } else if ((self==MChars || self==RChars) && equal(name,"as_str")) {
            extraMethod(i,self,AsStr,16705,1,1,RStr);
            // Chars::as_str borrows the dereferenced receiver for the call,
            // including when the original binding already holds &Chars.
            reborrow(receiver,TChars,RChars,0);
            subst(i,Erased);
        } else if (self==RStr && equal(name,"bytes")) {
            extraMethod(i,self,callbacks::Bytes,17417,1,0,BytesIter);
            borrow(receiver,RStr);
        } else if (self==BytesIter && equal(name,"position")) {
            extraMethod(i,self,callbacks::Position,11307,2,2,MaybeIndex);
            adjust(receiver,5,2,MutBytesIter);
            push(arg);
        } else if (self==MaybeIndex && equal(name,"unwrap_or")) {
            extraMethod(i,self,callbacks::UnwrapOr,12105,2,1,Usize);
            push(arg,Usize);
        } else if (self==RStr && equal(name,"is_empty")) {
            extraMethod(i,self,callbacks::Empty,17417,1,0,TBool);
            borrow(receiver,RStr);
        } else if (self==RStr && equal(name,"starts_with")) {
            extraMethod(i,self,callbacks::StartsWith,17417,2,1,TBool);
            borrow(receiver,RStr); push(arg,RStr);
        } else if (self==RStr && equal(name,"find")) {
            extraMethod(i,self,callbacks::Find,17417,2,1,MaybeIndex);
            borrow(receiver,RStr); push(arg,TChar);
        } else if (self==Str && equal(name,"chars")) {
            extraMethod(i,self,Chars,17417,1,0,TChars);
            adjust(receiver,5,0,RStr);
        } else {
            selectMethod(i);
            if (!failure && !arg) finishMethod(i);
        }
    }

    MIR_HD U constraint() const { return s->sig[b].self; }
    MIR_HD void reborrow(U i,U inner,U t,U kind) {
        adjust(i,2,0,inner); adjust(i,5,kind,t);
    }
    MIR_HD void closure(U i,U j) {
        if (!j) {
            U cb=find(node(i).aux);
            if (cb==None || nested!=None || body(cb).root!=body(b).def || body(cb).item!=i ||
                args(i).a!=1 || args(i).b!=1) { fail(95,i); return; }
            nested=cb;
            auto f=body(cb);
            U method=target(info[i].parent)[5];
            U params[2]{};
            if (f.params==2 && constraint()==ByteArgs && info[info[i].parent].form==Ref) {
                params[0]=SpanIndex; params[1]=ResultChar;
            } else if (f.params==1 && method==callbacks::Position) params[0]=U8;
            else if (f.params==1 && method==MapErr) params[0]=Error;
            else { fail(277,i); return; }
            for (U k=0;k<f.params;++k) parameter(child(i,k),params[k]);
            auto o=ownerRange(*this,b);
            U next=0;
            for (U k=i+1;k<o.base+o.size;++k)
                if (node(k).parent==i && kind(k,"Ty") && op(k,"Infer")) {
                    if (next>=f.params) { fail(95,k); return; }
                    set(k,params[next++]);
                }
            push(f.value,f.params==2 ? TUnit : method==MapErr ? OffsetError : TBool);
            return;
        }
        auto f=body(nested);
        if (target(info[i].parent)[5]==MapErr) { leaveClosure(i); return; }
        U a=f.params==2 ? U(CharArgs) : U(ByteArgs1);
        U env=TUnit;
        if (f.params==2) {
            if (!Image::capture(2*nested).stored) { fail(95,i); return; }
            env=intern(8,0,0,0,CaptureGeneric);
        }
        U sig=intern(14,2,0,0,a,ty(f.value));
        set(i,f.params==2 ? intern(13,0,0,f.def,Generic,FnMutKind,sig,env)
                          : intern(13,0,0,f.def,FnMutKind,sig,env));
        nested=None;
    }
    MIR_HD void callback(U i,U j,U fn) {
        U shape=constraint();
        if ((shape!=ByteArgs && shape!=CharArgs) || args(i).count!=3 ||
            ty(node(fn).def)!=MutGeneric) { fail(277,i); return; }
        if (!j) {
            if (nested!=None) {
                U base=node(fn).def;
                if (info[base].body!=body(b).def) { fail(95,i); return; }
                table<Capture>(l.capture)[2*nested]={body(nested).def,0,base,Mutable,
                    MutGeneric,MutGeneric,CaptureGeneric,0,0,0,None,fn};
            }
            set(fn,MutGeneric);
            reborrow(fn,Generic,MutGeneric,1);
            push(child(i,1),SpanIndex);
        } else if (j==1) push(child(i,2),shape==CharArgs ? U(ResultChar) : U(ByteResult));
        else {
            selected(i,2,callbacks::CallMut);
            subst(i,Generic,shape); set(i,TUnit);
        }
    }
    MIR_HD void generic(U i,U j,U fn,U to) {
        auto sig=s->sig[to];
        if (args(i).count!=4 || sig.self!=CharArgs || body(to).params!=3) {
            fail(61,i); return;
        }
        if (j<3) { push(child(i,j+1),j<2 ? sig.param[j] : 0); return; }
        U arg=child(i,3), t=ty(arg);
        if (!t || type(t).tag!=9 || type(t).aux!=1) { fail(308,arg); return; }
        U inner=param(type(t).first+1)[1];
        if (inner==Generic ? constraint()!=CharArgs : type(inner).tag!=13) {
            fail(277,arg); return;
        }
        reborrow(arg,inner,t,2);
        borrow(child(i,1),RStr);
        set(fn,intern(12,2,0,node(fn).def,inner)); subst(fn,inner);
        set(i,sig.result);
    }
    MIR_HD void maxByte(U i,U fn) {
        auto o=ownerRange(*this,b);
        U receiver=0, function=0;
        for (U k=fn+1;k<o.base+o.size;++k) if (node(k).parent==fn) {
            if (kind(k,"Ty") && leaf(k)==U8) receiver=k;
            if (kind(k,"PathSegment") && equal(text(node(k).name),"max_value")) function=k;
        }
        if (!receiver || !function) { fail(599,fn); return; }
        set(receiver,U8); selected(fn,2,callbacks::MaxByte);
        set(fn,intern(12,0,2,callbacks::MaxByte)); set(i,U8);
    }

    MIR_HD void solve(Frame &frame) {
#ifdef GPU_LEXER_DATAFLOW
        if (solved(frame)) return;
#endif
        U i=frame.site, expected=frame.expected, j=frame.step++;
        auto a=args(i);
        U first=a.count ? child(i,0) : 0, second=a.count>1 ? child(i,1) : 0;
        auto n=node(first);
        switch (info[i].form) {
        case Statement:
            // A nested item is checked by its own owner block.
            if (op(i,"Item") && !a.count) { --depth; return; }
            --frame.step; return Check::step(frame);
        case StmtList:
            if (j<a.count) return push(child(i,j),j==a.b ? expected : 0);
            if (a.count>a.b) set(i,site(child(i,a.b)).result);
            else {
                U last=a.count ? child(i,a.count-1) : 0;
                bool diverges=last && info[last].form==Statement && ty(child(last,0))==TNever;
                set(i,diverges ? TNever : TUnit);
            }
            --depth; return;
        case Method: {
            if (!j) return push(second);
            U top=depth;
            method(i,j);
            if (depth!=top) return;
            break;
        }
        case Apply:
            if (!expected && n.crate==2 && (n.def==Ok || n.def==Err) && constraint()==CharArgs) {
                // The callback fixes the error and payload parameters of
                // both constructors, including match arms used to bind it.
                frame.expected=ResultChar;
                --frame.step; return Check::step(frame);
            }
            if (n.resolution==2) {
                callback(i,j,first);
                if (j<2) return;
            } else if (!n.resolution && a.count==1) maxByte(i,first);
            else if ((n.crate==2 && n.def==callbacks::Panic) || (n.crate==1 && n.def==callbacks::BeginPanic)) {
                if (a.count!=2) { fail(61,i); return; }
                if (!j) return push(second,RStr);
                U t=n.crate==1 ? U(RStr) : 0;
                set(first,intern(12,0,n.crate,n.def,t));
                if (t) subst(first,t);
                set(i,TNever);
            } else if (n.crate==2 && n.def==Some && expected==MaybeIndex) {
                if (!j) return push(second,Usize);
                set(first,intern(12,0,2,Some,Usize)); subst(first,Usize); target(first).x[6]=1;
                set(i,MaybeIndex);
            } else if (n.resolution==1 && !n.crate && find(n.def)!=None &&
                       s->sig[find(n.def)].self==CharArgs) {
                generic(i,j,first,find(n.def));
                if (j<3) return;
            } else { --frame.step; return Check::step(frame); }
            break;
        case Path:
            if (node(i).crate==2 && node(i).def==Absent && expected==MaybeIndex) {
                set(i,MaybeIndex); subst(i,Usize);
            } else path(i);
            break;
        case Lambda:
            if (target(info[i].parent)[5]==OkOrElse) { --frame.step; return Check::step(frame); }
            closure(i,j);
            if (!j) return;
            break;
        case Ref:
            if (info[first].form==UnaryExpr && equal(text(node(first).name),"Deref")) {
                if (!j) return push(first,TChars);
                if (a.a!=1 && a.a!=2) { fail(95,i); return; }
                set(i,a.a==2 ? MChars : RChars);
                break;
            }
            if (a.a==1 && info[first].form==Path) {
                if (!j) return push(first,TChars);
                set(i,RChars);
                break;
            }
            if (info[first].form!=Lambda) { --frame.step; return Check::step(frame); }
            if (!j) return push(first);
            if (a.a!=2 || type(ty(first)).tag!=13) { fail(95,i); return; }
            set(i,intern(9,1,0,0,Erased,ty(first)));
            break;
        case Let:
            if (!j) return push(second);
            if (j==1) return push(first,ty(second));
            set(i,TBool); break;
        case Break:
            if (a.count) { --frame.step; return Check::step(frame); }
            if (a.a>=l.nodes || info[a.a].form!=Loop) { fail(95,i); return; }
            set(a.a,TUnit); set(i,TNever); break;
        case Record: {
            bool span=node(i).def==callbacks::Span;
            if (node(i).crate!=2 || (!span && node(i).def!=callbacks::From) ||
                a.count!=(span ? 2u : 1u)) { fail(95,i); return; }
            if (j<a.count) {
                U value=child(i,j), field=node(value).parent;
                if (!kind(field,"ExprField") || !equal(text(node(field).name),j ? "end" : "start"))
                    { fail(95,field); return; }
                info[field].field=j; return push(value,Usize);
            }
            set(i,span ? U(SpanIndex) : U(SliceStart)); break;
        }
        case Member: {
            if (!j) return push(first,SpanIndex);
            auto field=text(node(i).name);
            if (equal(field,"start")) info[i].field=0;
            else if (equal(field,"end")) info[i].field=1;
            else { fail(95,i); return; }
            set(i,Usize); break;
        }
        case Index:
            if (!j) return push(first,RStr);
            if (j==1) return push(second,SliceStart);
            borrow(first,RStr); selected(i,2,callbacks::Slice); subst(i,Str,SliceStart);
            set(i,Str); break;
        case Set:
            if (info[first].form!=UnaryExpr) { --frame.step; return Check::step(frame); }
            if (!j) return push(first,TChars);
            if (j==1) return push(second,TChars);
            if (info[first].form!=UnaryExpr || !equal(text(n.name),"Deref")) fail(95,first);
            set(i,TUnit); break;
        case UnaryExpr:
            if (!equal(text(node(i).name),"Deref")) { --frame.step; return Check::step(frame); }
            if (info[info[i].parent].form==Ref) {
                if (!j) return push(first);
                if (ty(first)!=MChars && ty(first)!=RChars) { fail(614,i); return; }
                // Mutability of a reborrow is checked on the lowered place in checkStored.
            } else if (!j) return push(first,MChars);
            set(i,TChars); break;
        case Convert:
            if (!j) return push(first);
            if (!((ty(first)==TChar && leaf(second)==U32) || (ty(first)==U8 && leaf(second)==U32) ||
                  (ty(first)==U32 && (leaf(second)==U8 || leaf(second)==U32)) ||
                  (ty(first)==U8 && leaf(second)==TChar))) { fail(605,i); return; }
            set(second,leaf(second)); set(i,ty(second)); break;
        case Lit:
            if (starts(text(node(i).name),"Byte(")) set(i,U8);
            else if (starts(text(node(i).name),"Str(")) set(i,RStr);
            else { --frame.step; return Check::step(frame); }
            break;
        case BinaryExpr:
            if (!j) return push(first);
            if (j==1) return push(second,ty(first));
            if (ty(first)==U8 && info[i].arith==Ne) set(i,TBool);
            else binary(i,first,second);
            break;
        default: --frame.step; return Check::step(frame);
        }
        expect(i,expected);
        --depth;
    }
    MIR_HD void analyze() {
        auto f=body(b);
        auto sig=s->sig[b];
        if (f.def!=f.root) return;
        if (!sig.result) fail(95,f.item);
        for (U j=0;j<f.params && !failure;++j) parameter(child(f.item,2*j),sig.param[j]);
        push(f.value,sig.result);
        while (depth && !failure) solve(s->frames[b][depth-1]);
        s->failure[b]=failure;
    }
};
} // namespace lexer_resolved
