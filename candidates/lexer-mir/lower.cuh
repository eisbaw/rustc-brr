#pragma once
#include "mirror.cuh"

namespace lir {
// Destination passing, with one entry, middle and exit PC per participating
// site. Siblings compute each other's continuations without publishing mutable
// state. No recursion or cross-thread patch list.
struct Lower {
    Image q;
    const Info *d;
    Module m;
    U body, i;
    const Body &f;
    const Info &s;
    const Operands &args;
    U error;

    MIR_HD Lower(Image image, const Info *info, Module out, U b, U site)
        : q(image), d(info), m(out), body(b), i(site), f(q.body(b)), s(d[i]),
          args(q.args(i)), error(0) {}
    MIR_HD U child(U j) const { return q.child(i,j); }
    MIR_HD Instruction &emit(U pc, Op op, U next=0) {
        Instruction &ins=m.code[pc];
        ins={};
        ins.op=op;
        ins.site=i;
        ins.body=f.def;
        ins.type=q.site(i).type;
        ins.dst=i;
        ins.next=next;
        return ins;
    }
    MIR_HD U nextArm(U arm) const {
        U parent=d[arm].parent, rank=d[arm].rank;
        return rank+1<q.args(parent).count ? begin(q.child(parent,rank+1)) : m.trap(body);
    }
    // A scalar pattern may denote a constant defined by a literal in the
    // same input. Do not equate its DefId with an enum discriminant.
    MIR_HD U character(U pat) const {
        if (!q.op(pat,"Expr")) return None;
        U site=q.child(pat,0);
        auto value=q.args(site);
        if (value.a==2) return value.b;
        auto n=q.node(site);
        if (!value.a && n.resolution==1 && !n.crate) {
            for (U j=0; j<q.l.bodies; ++j) {
                auto body=q.body(j);
                if (body.def!=n.def || !equal(q.text(body.kind),"Const")) continue;
                auto init=q.args(body.value);
                if (q.op(body.value,"Lit") && init.a==2) return init.b;
            }
        }
        return None;
    }
    MIR_HD U guardMiss(U arm) const {
        U parent=d[arm].parent, pat=q.child(arm,0);
        U literal=character(pat);
        for (U r=d[arm].rank+1; r<q.args(parent).count; ++r) {
            U a=q.child(parent,r), candidate=q.child(a,0);
            if (literal!=None) {
                bool alternative=q.op(candidate,"Or");
                bool possible=false;
                U count=alternative ? q.args(candidate).count : 1;
                for (U j=0; j<count; ++j) {
                    U k=character(alternative ? q.child(candidate,j) : candidate);
                    if (k==None || k==literal) possible=true;
                }
                if (!possible) continue;
            }
            // A previously successful tuple prefix establishes the same
            // test for a later unguarded (_, wildcard) alternative.
            if (q.op(pat,"Tuple") && q.args(pat).count==2 &&
                q.op(candidate,"Or") && q.args(a).count==2) {
                U key=character(q.child(pat,0));
                for (U j=0; j<q.args(candidate).count; ++j) {
                    U tuple=q.child(candidate,j);
                    if (key!=None && q.op(tuple,"Tuple") && q.args(tuple).count==2 &&
                        character(q.child(tuple,0))==key && q.op(q.child(tuple,1),"Wild"))
                        return begin(q.child(a,1));
                }
            }
            return begin(a);
        }
        return m.trap(body);
    }
    // Thread a known short-circuit result through enclosing logical
    // operations. Preserve a value when the eventual consumer needs it.
    MIR_HD U shortcut(Instruction &x, U post) const {
        bool value=s.arith==Or;
        U j=i;
        for (U depth=0; depth<q.l.nodes; ++depth) {
            U p=d[j].parent, rank=d[j].rank;
            auto parent=d[p];
            if (parent.form==If && rank==0) {
                if (!value && q.args(p).count==2) return end(p);
                return begin(q.child(p,value ? 1 : 2));
            }
            if (parent.form==Arm && rank==1 && q.args(p).count==3)
                return value ? begin(q.child(p,2)) : guardMiss(p);
            if (lazy(parent)) {
                if (rank==0 && value==(parent.arith==And)) return begin(q.child(p,1));
            } else if (parent.form==UnaryExpr && parent.arith==Not) {
                value=!value;
            } else {
                if (value!=(s.arith==Or)) return post;
                x.dst=j;
                return end(j);
            }
            j=p;
        }
        return post;
    }
    MIR_HD U miss() const {
        for (U j=i,k=0; k<q.l.nodes; ++k) {
            U p=d[j].parent, r=d[j].rank;
            if (d[p].form==Arm) return nextArm(p);
            if (d[p].form==Let) return middle(p);
            if (d[p].form==Pattern && q.op(p,"Or") && r+1<q.args(p).count)
                return begin(q.child(p,r+1));
            if (d[p].form!=Pattern && d[p].form!=PatternField) break;
            j=p;
        }
        return m.trap(body);
    }
    MIR_HD U after() {
        if (i==f.value) return m.ret(body);
        U p=s.parent, r=s.rank;
        auto parent=d[p];
        auto a=q.args(p);
        if (s.form==Param) {
            for (U j=0; j<f.params; ++j)
                if (paramSite(q,f,j)==i)
                    return j+1<f.params ? begin(paramSite(q,f,j+1)) : begin(f.value);
        }
        if (r==None) { error=10; return m.trap(body); }
        switch (parent.form) {
        case If: return r==0 ? middle(p) : end(p);
        case Loop: return begin(p);
        case Match: return r==0 ? begin(q.child(p,1)) : middle(p);
        case Arm:
            if (r==0) return begin(q.child(p,1));
            return r+1<a.count ? middle(p) : end(p);
        case Set: case Modify: return r==1 ? begin(q.child(p,0)) : middle(p);
        case Let: case Local: return r==1 ? begin(q.child(p,0)) : end(p);
        case Param: return end(p);
        case Pattern:
            if (q.op(p,"Or")) return end(p);
            return r+1<a.count ? begin(q.child(p,r+1)) : end(p);
        case PatternField: return end(p);
        case Convert: return middle(p);
        default: break;
        }
        if (lazy(parent)) return r==0 ? middle(p) : end(p);
        return r+1<a.count ? begin(q.child(p,r+1)) : middle(p);
    }

    MIR_HD void pattern(U next) {
        U p=s.parent;
        Instruction &project=emit(begin(i),PatternPlace,middle(i));
        project.a=p;
        project.b=None;
        project.extra=s.derefs;
        switch (d[p].form) {
        case Arm: project.a=q.child(d[p].parent,0); break;
        case Let: case Local:
            if (d[p].form==Local && !q.args(p).a) {
                project.op=Declare; project.next=next; return;
            }
            project.a=q.child(p,1); break;
        case PatternField:
            project.a=d[p].parent; project.b=d[p].field;
            if (project.b==None) error=11;
            break;
        case Pattern:
            if (q.op(p,"Tuple") || q.op(p,"TupleStruct")) {
                if (q.args(p).a!=None) error=12;
                project.b=s.rank;
            }
            break;
        case Param: break;
        default: error=13;
        }
        auto &test=emit(middle(i),Jump,end(i));
        auto &finish=emit(end(i),Jump,next);
        test.a=i;
        if (q.op(i,"Binding")) {
            if (s.binding==None) { error=14; return; }
            auto bind=q.binding(s.binding);
            finish.op=Bind;
            finish.dst=bind[1];
            finish.a=i;
            finish.b=bind[2];
            finish.extra=bind[3];
            if (args.count) test.next=begin(child(0));
        } else if (q.op(i,"Wild")) {
            return;
        } else if (q.op(i,"Expr") || q.op(i,"Range")) {
            auto value=q.args(child(0));
            if (q.op(i,"Range")) {
                if (args.count!=2 || !value.a || !q.args(child(1)).a) { error=15; return; }
                test.op=TestRange;
                test.b=value.b; test.extra=q.args(child(1)).b;
                test.flags=args.a;
            } else if (value.a) {
                test.op=TestLiteral; test.b=value.b; test.extra=value.c; test.flags=value.a;
            } else if (character(i)!=None) {
                test.op=TestLiteral; test.b=character(i); test.flags=2;
            } else {
                variant(test,child(0));
            }
        } else if (q.op(i,"Or") || q.op(i,"Tuple") || q.op(i,"Struct") ||
                   q.op(i,"TupleStruct")) {
            if (q.op(i,"Struct") || q.op(i,"TupleStruct")) variant(test,i);
            if (args.count) test.next=begin(child(0));
        } else error=16;
        if (test.op!=Jump) test.other=miss();
    }
    MIR_HD void variant(Instruction &test, U pat) {
        test.op=TestVariant;
        test.crate=q.typed(pat)[5] ? q.typed(pat)[4] : q.node(pat).crate;
        test.def=q.typed(pat)[5] ? q.typed(pat)[5] : q.node(pat).def;
        test.b=discriminant(q,test.crate,test.def);
        if (!test.def) error=17;
    }
    MIR_HD bool copyable() const {
        auto ty=q.type(q.site(i).type);
        if (ty.tag<=5 || ty.tag==7 || ty.tag==10 || ty.tag==12 || ty.tag==14) return true;
        if (ty.tag==9) return !ty.aux;
        if (ty.tag!=11) return false;
        // The only external Copy places consumed by value here are Ordering
        // and Option of a scalar. Other foreign ADTs are moved conservatively.
        if (ty.crate) {
            auto name=q.text(q.typed(i)[0]);
            // Canonical diagnostic spelling uses the defining crate.
            if (ty.crate==2 && ty.def==30986 && !ty.count &&
                (q.p[0]==0x344e4951 || equal(name,"std::cmp::Ordering") ||
                 equal(name,"core::cmp::Ordering"))) return true;
            if (ty.crate==2 && ty.def==44817 && ty.count==1 &&
                (q.p[0]==0x344e4951 || starts(name,"std::option::Option<") || starts(name,"core::option::Option<"))) {
                auto p=q.param(ty.first);
                return p[0]==1 && q.type(p[1]).tag<=7;
            }
            return false;
        }
        // Look up an explicit local impl of core marker Copy, keyed by its
        // resolved self type. The frozen module uses no generic Copy impl.
        for (U j=0; j<q.l.owners; ++j) {
            auto owner=q.owner(j);
            auto impl=q.node(owner.base);
            if (!impl.crate || impl.aux>=q.l.nodes || !q.kind(owner.base,"Item")) continue;
            auto self=q.node(impl.aux);
            if (self.crate || self.def!=ty.def || !q.kind(impl.aux,"Ty")) continue;
            for (U h=owner.base+1; h<owner.base+owner.size; ++h) {
                auto n=q.node(h);
                if (n.def==impl.def && n.crate==impl.crate && equal(q.text(n.name),"Copy"))
                    return true;
            }
        }
        return false;
    }
    MIR_HD bool isPlace() const {
        auto parent=d[s.parent];
        if (parent.form==Set || parent.form==Modify) return !s.rank;
        if (parent.form==Ref || parent.form==Member || parent.form==Match) return true;
        if (s.firstAdjust!=None) {
            U kind=q.adj(s.firstAdjust).kind;
            return kind==2 || kind==5;
        }
        return parent.form==UnaryExpr && equal(q.text(q.node(s.parent).name),"Deref");
    }
    MIR_HD void path(Instruction &x) {
        auto n=q.node(i);
        auto t=q.type(x.type);
        if (n.resolution==2) {
            x.a=n.def;
            x.op=isPlace() ? Place : copyable() ? Copy : Move;
            if (n.def>=q.l.nodes) { error=18; return; }
            if (d[n.def].body!=f.def) {
                for (U j=0; j<q.l.captures; ++j) {
                    auto c=q.capture(j);
                    if (c.closure==f.def && c.base==n.def) {
                        x.flags=x.op;
                        x.op=Upvar;
                        x.b=c.slot; x.extra=c.use;
                        if (c.count) error=19;
                        return;
                    }
                }
                error=20;
            }
        } else {
            x.op=Constant;
            x.crate=t.tag==12 ? t.crate : n.crate;
            x.def=t.tag==12 ? t.def : n.def;
            x.extra=t.tag==11 ? discriminant(q,x.crate,x.def) : None;
            if (!x.def) error=21;
        }
    }
    MIR_HD void literal(Instruction &x) {
        x.op=Literal; x.a=args.b; x.b=args.c; x.extra=args.a;
        if (args.a) return;
        // QIN4 retained these literal payloads only in the interned pool.
        auto name=q.text(q.node(i).name);
        if (starts(name,"Str(")) { x.op=String; x.a=q.node(i).name; }
        else if (starts(name,"Byte(")) x.a=decimal(name+5);
        else if (starts(name,"Int(Pu128(")) x.a=decimal(name+10);
        else error=22;
    }
    MIR_HD void call(Instruction &x) {
        bool direct=s.form==Apply && !q.typed(i)[5];
        bool skip=direct || s.form==Method;
        x.op=Call;
        x.first=args.first+skip;
        x.count=args.count-skip;
        x.a=x.count ? child(skip) : 0;
        x.b=x.count>=2 ? child(skip+1) : 0;
        if (direct) {
            auto fun=q.type(q.site(child(0)).type);
            if (fun.tag!=12) { error=23; return; }
            x.crate=fun.crate; x.def=fun.def;
            if (isConstructor(q,child(0))) {
                x.op=Aggregate; x.extra=discriminant(q,x.crate,x.def); return;
            }
        } else {
            x.crate=q.typed(i)[4]; x.def=q.typed(i)[5];
        }
        if (!x.def) error=24;
        x.unwind=m.resume(body);
        if (q.type(x.type).tag==7) x.next=m.trap(body);
        if (s.form==Index) x.flags=IndexResult;
    }
    MIR_HD U adjustments() {
        U post=end(i);
        if (s.firstAdjust==None) return post;
        U pc=m.adjust(q.l.bodies,s.firstAdjust);
        for (U j=s.firstAdjust; j<q.l.adjustments && q.adj(j).node==i; ++j) {
            auto a=q.adj(j);
            U next=j+1<q.l.adjustments && q.adj(j+1).node==i ? m.adjust(q.l.bodies,j+1) : post;
            auto &x=emit(m.adjust(q.l.bodies,j),Coerce,next);
            x.a=i; x.b=a.aux; x.type=a.type;
            switch (a.kind) {
            case 1: x.op=Never; x.next=m.trap(body); break;
            case 2: x.op=Deref; break;
            case 5: x.op=Borrow; x.b=a.aux+1; break;
            case 8: x.op=Coerce; break;
            default: error=25;
            }
        }
        return pc;
    }
    MIR_HD void lower() {
        if (s.form==Bad) { error=26; return; }
        U next=after();
        U p=s.parent;
        if (s.form==Pattern) { pattern(next); return; }
        U a=args.count ? child(0) : 0;
        U b=args.count>1 ? child(1) : 0;
        auto &entry=emit(begin(i),Jump,args.count ? begin(a) : middle(i));
        auto &finish=emit(end(i),Jump,next);
        if (d[p].form==If && s.rank>0 && s.rank!=None) {
            finish.op=Join; finish.a=i; finish.dst=p; finish.type=q.site(i).result;
        } else if (lazy(d[p]) && s.rank==1) {
            finish.op=Join; finish.a=i; finish.dst=p; finish.type=q.site(i).result;
        }
        U post=adjustments();
        auto &x=emit(middle(i),Jump,post);
        x.a=a; x.b=b;
        switch (s.form) {
        case ExprBlock: x.op=Join; break;
        case StmtList:
            x.op=args.count>args.b ? Join : Unit;
            x.a=x.op==Join ? child(args.count-1) : 0;
            finish.op=ScopeEnd;
            break;
        case Statement:
            x.op=ScopeEnd;
            break;
        case Local:
            entry.next=begin(args.a ? b : a);
            finish.op=ScopeEnd;
            break;
        case Param:
            entry.op=Input;
            entry.a=None;
            for (U j=0; j<f.params; ++j)
                if (paramSite(q,f,j)==i) entry.a=j;
            if (entry.a==None) error=27;
            break;
        case PatternField: break;
        case Arm:
            if (args.count==3) {
                x.op=Branch;
                x.a=b; x.next=begin(child(2)); x.other=guardMiss(i);
            }
            finish.op=Join; finish.dst=p; finish.a=child(args.count-1);
            finish.type=q.site(p).type;
            break;
        case Path: path(x); break;
        case Lit: literal(x); break;
        case Method:
            entry.next=begin(b);
            call(x);
            break;
        case Apply: case Index: call(x); break;
        case Record: case Tuple:
            x.op=Aggregate; x.crate=q.node(i).crate; x.def=q.node(i).def;
            x.extra=discriminant(q,x.crate,x.def);
            x.first=args.first; x.count=args.count;
            break;
        case Lambda:
            entry.next=middle(i); // Construction never evaluates the nested body.
            x.op=Closure; x.def=q.node(i).aux; x.a=0; x.b=0;
            for (U j=0; j<q.l.captures; ++j)
                if (q.capture(j).closure==x.def) {
                    if (!x.count) x.first=j;
                    if (x.first+x.count!=j) error=28;
                    ++x.count;
                }
            break;
        case Ref: x.op=Borrow; x.b=args.a; break;
        case Member: x.op=Field; x.b=s.field; x.flags=isPlace() ? Place : copyable() ? Copy : Move;
            if (s.field==None) error=29;
            break;
        case UnaryExpr:
            if (s.arith) { x.op=Unary; x.extra=s.arith; }
            else if (equal(q.text(q.node(i).name),"Deref")) {
                x.op=Deref; x.flags=isPlace() ? Place : copyable() ? Copy : Move;
            } else error=30;
            break;
        case BinaryExpr:
            if (q.typed(i)[5]) call(x);
            else if (lazy(s)) {
                x.op=Branch; x.extra=s.arith;
                U shortEdge=shortcut(x,post);
                x.next=s.arith==And ? begin(b) : shortEdge;
                x.other=s.arith==And ? shortEdge : begin(b);
            } else {
                x.op=Binary; x.extra=s.arith;
                if (!x.extra) error=31;
            }
            break;
        case Convert: x.op=Cast; break;
        case Set: case Modify:
            // Rust's simple and primitive compound assignments evaluate RHS first.
            entry.next=begin(b); x.op=s.form==Set ? Assign : AssignOp;
            x.extra=s.arith;
            if (s.form==Modify && !s.arith) error=32;
            break;
        case If:
            entry.op=Unit;
            x.op=Branch; x.next=begin(b);
            x.other=args.count==3 ? begin(child(2)) : post;
            break;
        case Let:
            entry.op=Literal; entry.a=1; entry.next=begin(b);
            x.op=Literal; x.a=0; x.b=0;
            break;
        case Match: break; // Scrutinee continuation enters the first arm.
        case Loop: break; // Break writes the loop result and branches here.
        case Break: case Continue:
            if (args.a>=q.l.nodes || d[args.a].form!=Loop) { error=33; break; }
            x.next=s.form==Break ? middle(args.a) : begin(args.a);
            if (s.form==Break) {
                x.op=args.count ? Join : Unit;
                x.dst=args.a;
                x.type=q.site(args.a).type;
            }
            break;
        case Ret: x.op=Return; x.next=0; break;
        default: error=34;
        }
    }
};
} // namespace lir
