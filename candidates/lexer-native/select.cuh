#pragma once
#include "graph.cuh"

namespace native {
// External identities in the pinned 520023de9 core. These are intrinsic
// selections for concrete types, not symbols looked up at runtime.
enum Core : U {
    TryBranch=5127, FromResidual=5130, Digit=7116, Ascii=7149, FromU32=7212,
    Next=11309, IsSome=12107, OkOr=12142, OkOrElse=12144, MapErr=13228,
    AsStr=16707, Chars=17443, Unequal=30979, ContinueTag=40890, BreakTag=40893,
    Absent=44820, Some=44822, Ok=45243, Err=45246, Length=48189
};
enum Condition : U { Equal=0, Different=1, Higher=8, AtMost=9 };

// Each site has disjoint scratch. Only global branches need a second pass.
// Register convention: argument pairs x0-5, environment x6-7,
// temporary pairs x9-12, scratch x13-16, saved LR at sp+0.
template<class Context = Work> struct Selector {
    Context w;
    U body;
    Fragment &f;

    MIR_HD void emit(U word) {
        if (f.count==48) f.failure=96;
        else f.words[f.count++]=word;
    }
    MIR_HD void imm(U rd, U value) {
        emit(0xd2800000|((value&65535)<<5)|rd);
        if (value>>16) emit(0xf2a00000|((value>>16)<<5)|rd);
    }
    MIR_HD void mov(U rd, U src) { emit(0xaa0003e0|(src<<16)|rd); }
    MIR_HD void cmp(U reg, U value) {
        if (value<=4095) emit(0xf100001f|(value<<10)|(reg<<5));
        else { imm(16,value); emit(0xeb10001f|(reg<<5)); }
    }
    MIR_HD void cset(U rd, U cond) { emit(0x9a9f07e0|((cond^1)<<12)|rd); }
    MIR_HD void load(U rd, U offset) { emit(0xf94003e0|((offset/8)<<10)|rd); }
    MIR_HD void save(U rd, U offset) { emit(0xf90003e0|((offset/8)<<10)|rd); }
    MIR_HD void pair(U rd, U site) {
        U off=w.local(site); load(rd,off); load(rd+1,off+8);
    }
    MIR_HD void store(U site, U src=9) {
        U off=w.local(site); save(src,off); save(src+1,off+8);
    }
    MIR_HD void address(U rd, U site) {
        imm(rd,w.local(site));
        emit(0x8b2063e0|(rd<<16)|rd); // add xd,sp,xd
    }
    MIR_HD void link(U target, U word) {
        if (!target || f.links==3) { f.failure=96; return; }
        f.edge[f.links++]={f.count,target};
        emit(word);
    }
    MIR_HD void jump(U to) { link(w.skip(to),0x14000000); }
    MIR_HD void conditional(U to, U cond) { link(w.skip(to),0x54000000|cond); }
    MIR_HD void call(U def) {
        U b=w.find(def);
        if (b==None || !w.plan->live[b]) { f.failure=404; return; }
        link(w.m.slots+b,0x94000000);
    }
    MIR_HD void epilogue(U site) {
        if (site) pair(0,site);
        else { imm(0,0); imm(1,0); }
        load(30,0);
        imm(16,w.reach[body].frame);
        emit(0x8b3063ff); // add sp,sp,x16
        emit(0xd65f03c0);
    }
    MIR_HD void branchLocal(U at) {
        f.words[at]|=(f.count-at)<<5;
    }
    // Same UTF-8 decode as borrowed-aggregates, with a (scalar, present)
    // result and no skipping. Rust's str contract guarantees valid UTF-8.
    MIR_HD void advance() {
        constexpr U decode[]={
            0xa940312b, // ldp x11,x12,[x9]
            0xaa1f03ed, // mov x13,xzr
            0xeb0c017f, // cmp x11,x12
            0x54000220, // b.eq store
            0x3840156d, // ldrb w13,[x11],#1
            0x363801cd, // tbz w13,#7,store
            0x5280002e, // mov w14,#1
            0x3628008d, // tbz w13,#5,init
            0x5280004e, // mov w14,#2
            0x3620004d, // tbz w13,#4,init
            0x5280006e, // mov w14,#3
            0x528007ef, // init: mov w15,#63
            0x1ace25ef, // lsrv w15,w15,w14
            0x0a0f01ad, // and w13,w13,w15
            0x3840156f, // loop: ldrb w15,[x11],#1
            0x120015ef, // and w15,w15,#63
            0x2a0d19ed, // orr w13,w15,w13,lsl #6
            0x710005ce, // subs w14,w14,#1
            0x54ffff81, // b.ne loop
            0xd280002a, // mov x10,#1
            0xf900012b  // store: str x11,[x9]
        };
        imm(10,0);
        for (auto op: decode) emit(op);
        mov(9,13);
    }
    MIR_HD void binary(U op) {
        switch (op) {
        case Add: emit(0x0b0b0129); break; // add w9,w9,w11
        case Sub: emit(0xcb0b0129); break; // sub x9,x9,x11
        case Mul: emit(0x1b0b7d29); break; // mul w9,w9,w11
        case Ne: case Eq: case Le: case Gt:
            emit(0xeb0b013f);
            cset(9,op==Ne ? Different : op==Eq ? Equal : op==Le ? AtMost : Higher);
            break;
        default: f.failure=95;
        }
        imm(10,0);
    }
    MIR_HD void callback(const Instruction &x) {
        auto &closure=w.m.code[middle(x.b)];
        if (closure.op!=Closure) { f.failure=95; return; }
        mov(6,11); mov(7,12);
        call(closure.def);
    }
    MIR_HD bool intrinsic(const Instruction &x) const {
        Types t{w.q};
        auto source=t.get(w.q.site(x.a).type), a=t.get(w.q.site(x.a).result);
        auto b=t.get(w.q.site(x.b).result), r=t.get(x.type);
        bool two=x.def==Digit || x.def==OkOr || x.def==OkOrElse || x.def==Unequal || x.def==MapErr;
        if (x.count!=(two ? 2u : 1u)) return false;
        switch (x.def) {
        case Chars: case Length: return t.string(a);
        case AsStr: return t.core(source,47451) && t.string(r);
        case Next:
            // x9 must contain a pointer to an iterator slot. An implicit
            // borrow of a Chars value would need separate materialization.
            return source.tag==9 && source.aux==1 && t.core(t.arg(source,1),47451)
                && t.optionChar(r);
        case Ascii: case Digit: return source.tag==2;
        case FromU32: return a.tag==4 && a.aux==3;
        case IsSome: return t.optionChar(t.arg(a,1));
        case Unequal: return t.optionChar(t.arg(a,1)) && t.optionChar(t.arg(b,1));
        case OkOr: case OkOrElse: {
            Type payload=t.arg(a,0);
            return t.core(a,44817) && (payload.tag==2 || (payload.tag==4 && payload.aux==3))
                && t.core(r,45239) && t.error(t.arg(r,1));
        }
        case TryBranch: return t.core(a,45239) && t.error(t.arg(a,1)) && t.core(r,40887);
        case FromResidual: return t.core(a,45239) && t.core(r,45239)
            && t.error(t.arg(a,1)) && t.error(t.arg(r,1));
        case MapErr: return t.core(a,45239) && t.error(t.arg(a,1)) && t.result(r);
        default: return false;
        }
    }
    MIR_HD void invoke(const Instruction &x) {
        if (!x.crate) {
            auto b=w.find(x.def);
            if (b==None || x.count>3 || x.count!=w.q.body(b).params) { f.failure=95; return; }
            for (U j=0; j<x.count; ++j) pair(2*j,w.q.p[w.q.l.edge+x.first+j]);
            call(x.def);
            mov(9,0); mov(10,1);
            return;
        }
        if (x.crate!=2 || !intrinsic(x)) { f.failure=95; return; }
        pair(9,x.a);
        if (x.count==2) pair(11,x.b);
        switch (x.def) {
        case Chars: emit(0x8b0a012a); break; // end = ptr + bytes
        case AsStr: emit(0xcb09014a); break; // bytes = end - ptr
        case Length: mov(9,10); imm(10,0); break;
        case Next: advance(); break;
        case Ascii: cmp(9,127); cset(9,AtMost); imm(10,0); break;
        case IsSome: mov(9,10); imm(10,0); break;
        case OkOr:
            cmp(10,0);
            emit(0x9a890169); // csel x9,x11,x9,eq
            cset(10,Equal);
            break;
        case OkOrElse: {
            // Call the closure only for None.
            cmp(10,0); cset(10,Equal);
            U done=f.count; emit(0xb400000a);
            callback(x); mov(9,0); imm(10,1);
            branchLocal(done);
            break;
        }
        case MapErr: {
            U done=f.count; emit(0xb400000a);
            mov(0,9); imm(1,0);
            callback(x);
            mov(9,0); emit(0x9100042a); // error ordinal + 1
            branchLocal(done);
            break;
        }
        case TryBranch: case FromResidual:
            // Result and ControlFlow share a payload and failure bit here.
            break;
        case Digit: {
            auto &base=w.m.code[middle(x.b)];
            if (base.op!=Literal || base.a!=16) { f.failure=95; return; }
            // ASCII digits or folded [a-f]. Out of range underflows unsigned.
            emit(0x5100c12b); // sub w11,w9,#48
            cmp(11,9); cset(10,AtMost);
            U letter=f.count; emit(0x54000008); // b.hi
            mov(9,11);
            U done=f.count; emit(0xb500000a); // cbnz
            branchLocal(letter);
            imm(12,32);
            emit(0x2a0c0129); // orr w9,w9,w12
            emit(0x51018529); // sub w9,w9,#97
            cmp(9,5); cset(10,AtMost);
            emit(0x11002929); // add w9,w9,#10
            branchLocal(done);
            break;
        }
        case FromU32:
            cmp(9,0x10ffff); cset(10,AtMost);
            imm(11,0xd800);
            emit(0x4b0b012b); // sub w11,w9,w11
            cmp(11,2047); cset(11,Higher);
            emit(0x8a0b014a); // and x10,x10,x11
            break;
        case Unequal:
            // Option<char> comparison. Ignore the payload for None.
            cmp(10,0); emit(0x9a8903e9); // csel x9,xzr,x9,eq
            cmp(12,0); emit(0x9a8b03eb);
            emit(0xca0c014a); emit(0xca0b0129);
            emit(0xaa0a0129); cmp(9,0); cset(9,Different); imm(10,0);
            break;
        default: f.failure=95;
        }
    }
    MIR_HD void lower(U pc) {
        f.count=f.links=f.failure=0;
        if (w.skip(pc)!=pc) return;
        auto &x=w.m.code[pc];
        switch (x.op) {
        case Input:
            if (x.a>=3) { f.failure=95; return; }
            store(x.dst,2*x.a);
            jump(x.next); return;
        case Unit: imm(9,0); imm(10,0); break;
        case Constant:
            if (x.extra==None) { f.failure=95; return; }
            imm(9,x.extra); imm(10,0); break;
        case Literal:
            if (x.b) { f.failure=95; return; }
            imm(9,x.a); imm(10,0); break;
        case PatternPlace:
            if ((x.b!=None && x.b!=0) || x.extra) { f.failure=95; return; }
            pair(9,x.a); break;
        case Bind: case Place: case Copy: case Join:
            pair(9,x.a); break;
        case Move:
            f.failure=w.moved(w.reach[body],x);
            pair(9,x.a); break;
        case Borrow:
            if (x.b!=Mutable) { f.failure=95; return; }
            if ((f.failure=w.overlap(w.reach[body],x))) return;
            address(9,w.m.code[middle(x.a)].a);
            imm(10,0);
            break;
        case Closure:
            if (x.count>2) { f.failure=95; return; }
            for (U j=0; j<2; ++j) {
                if (j>=x.count) imm(9+j,0);
                else {
                    auto c=w.q.capture(x.first+j);
                    if (c.use!=1 || c.count) { f.failure=95; return; }
                    address(9+j,c.base);
                }
            }
            break;
        case Upvar:
            if (x.b>1 || x.extra!=1) { f.failure=95; return; }
            load(11,8+8*x.b);
            emit(0xa9402969); // ldp x9,x10,[x11]
            break;
        case Aggregate:
            pair(9,x.a);
            if (!x.crate && x.count==2 && Types{w.q}.tuple(w.q.type(x.type))) load(10,w.local(x.b));
            else if (x.crate==2 && x.count==1 && (x.def==Ok || x.def==Err || x.def==Some))
                imm(10,x.def!=Ok);
            else { f.failure=95; return; }
            break;
        case Unary:
            if (x.extra!=Not) { f.failure=95; return; }
            load(9,w.local(x.a)); cmp(9,0); cset(9,Equal); imm(10,0); break;
        case Binary:
            load(9,w.local(x.a)); load(11,w.local(x.b));
            binary(x.extra); break;
        case Assign: case AssignOp: {
            auto &dst=w.m.code[middle(x.a)];
            if (dst.op!=Place) { f.failure=95; return; }
            if (x.op==Assign) pair(9,x.b);
            else { load(9,w.local(dst.a)); load(11,w.local(x.b)); binary(x.extra); }
            store(dst.a);
            imm(9,0); imm(10,0); break;
        }
        case Cast: {
            auto ty=w.q.type(x.type);
            load(9,w.local(x.a));
            if (ty.tag==4 && ty.aux==1) emit(0x53001d29); // uxtb w9,w9
            else if (ty.tag!=2 && !(ty.tag==4 && ty.aux==3)) { f.failure=95; return; }
            imm(10,0); break;
        }
        case Call: invoke(x); break;
        case Branch:
            pair(9,x.a);
            if (x.extra) store(x.dst);
            cmp(9,0); conditional(x.other,Equal);
            jump(x.next); return;
        case TestVariant:
            pair(9,x.a);
            if (x.crate==2) {
                if (x.def!=ContinueTag && x.def!=BreakTag && x.def!=Some && x.def!=Absent) {
                    f.failure=95; return;
                }
                cmp(10,x.def==BreakTag || x.def==Some);
            } else if (!x.crate && x.b!=None) cmp(9,x.b);
            else { f.failure=95; return; }
            conditional(x.other,Different); jump(x.next); return;
        case TestLiteral:
            load(9,w.local(x.a)); cmp(9,x.b);
            conditional(x.other,Different); jump(x.next); return;
        case Return: epilogue(x.a); return;
        case Unreachable: case Resume: emit(0xd4200000); return;
        default: f.failure=95; return;
        }
        store(x.dst);
        jump(x.next);
    }
};
} // namespace native
