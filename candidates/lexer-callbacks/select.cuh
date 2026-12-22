#pragma once
#include "../lexer-parallel/index.cuh"

namespace callbacks {
using namespace native;
using parallel::Context;

// Additional core DefIds from the pinned QIN5 crate pair.
enum CoreOp : U {
    Clone=3789, CallMut=4861, LenUtf8=7122, Position=11475, UnwrapOr=12122,
    Panic=12561, Map=13215, Bytes=17445, StartsWith=17453, Find=17458,
    MaxByte=28531, Slice=40958, Span=40995, From=41017, Empty=48190,
    CharIter=47451, ByteIter=47467, Option=44817, Result=45239
};
constexpr U BeginPanic=7303; // std

struct Shapes : Types {
    MIR_HD bool index(Type t) const { return t.tag==4 && !t.aux; }
    MIR_HD bool byte(Type t) const { return t.tag==4 && t.aux==1; }
    MIR_HD bool span(Type t, U def=Span) const { return core(t,def) && index(arg(t,0)); }
    MIR_HD bool position(Type t) const { return core(t,Option) && index(arg(t,0)); }
    MIR_HD bool escaped(Type t) const {
        return core(t,Result) && (arg(t,0).tag==2 || byte(arg(t,0))) && error(arg(t,1));
    }
    MIR_HD bool callbackRef(Type t) const {
        return t.tag==9 && t.aux==1 && arg(t,1).tag==15 && !arg(t,1).aux;
    }
    MIR_HD Type source(U site) const { return get(q.site(site).type); }
    MIR_HD Type adjusted(U site) const { return get(q.site(site).result); }
};

// Callbacks, including local byte adapters, are (environment, code) pairs.
// The code receives x0 = environment, x1..2 = Range, x3 = scalar or zero,
// x4 = 0 on success or 1 + EscapeError discriminant. A local environment
// borrows the outer FnMut pair for the duration of the synchronous call.
MIR_HD inline bool adapter(Image q, const Instruction &x) {
    return x.op==Closure && x.count==1 && q.capture(x.first).use==Mutable;
}

struct Select : Selector<Context> {
    MIR_HD void zero() { imm(9,0); imm(10,0); }
    MIR_HD void adapt(const Instruction &x) {
        auto c=w.q.capture(x.first);
        auto b=w.find(x.def);
        if (b==None || !w.plan->live[b]) { f.failure=404; return; }
        Shapes t{{w.q}};
        auto fn=w.q.body(b);
        if (c.closure!=x.def || c.count || c.slot || !t.callbackRef(t.source(c.base)) ||
            fn.params!=2 || !t.span(t.source(paramSite(w.q,fn,0))) ||
            !t.escaped(t.source(paramSite(w.q,fn,1)))) { f.failure=95; return; }
        address(9,c.base);
        link(w.m.slots+b,0x1000000a); // adr x10,closure (resolved before publish)
    }
    MIR_HD void incoming(const Instruction &x) {
        if (!x.a) {
            save(0,8); // environment slot read by Upvar
            store(x.dst,1);
        } else {
            // Recover the internal Result pair (payload, is_err).
            emit(0xd1000489); // sub x9,x4,#1
            cmp(4,0);
            emit(0x9a890069); // csel x9,x3,x9,eq
            cset(10,Different);
            store(x.dst);
        }
        jump(x.next);
    }
    MIR_HD void callMut(const Instruction &x, Shapes t) {
        if (x.count!=3 || !t.callbackRef(t.adjusted(x.a)) || !t.span(t.adjusted(x.b))) {
            f.failure=95; return;
        }
        U arg=w.q.p[w.q.l.edge+x.first+2];
        if (!t.escaped(t.adjusted(arg))) { f.failure=95; return; }
        pair(9,x.a);
        mov(0,9);
        pair(1,x.b);
        pair(3,arg);
        cmp(4,0);
        emit(0x91000464); // add x4,x3,#1
        emit(0x9a8403e4); // csel x4,xzr,x4,eq
        emit(0x9a9f0063); // csel x3,x3,xzr,eq
        emit(0xd63f0140); // blr x10
        zero();
    }
    MIR_HD void map(const Instruction &x, Shapes t) {
        auto fn=t.source(x.b), a=t.adjusted(x.a), r=t.get(x.type);
        if (x.count!=2 || !t.escaped(a) || t.arg(a,0).tag!=2 ||
            !t.escaped(r) || !t.byte(t.arg(r,0)) || fn.tag!=12 || fn.crate) {
            f.failure=95; return;
        }
        pair(9,x.a);
        U done=f.count; emit(0xb500000a); // cbnz x10,done
        mov(0,9); imm(1,0); call(fn.def);
        mov(9,0); imm(10,0);
        branchLocal(done);
    }
    // Both calls return Option<usize>. Position's actual predicate is a
    // separate native closure, so keep its loop index in the result slot
    // across the call. Find accepts a single ASCII char in this projection.
    MIR_HD void search(const Instruction &x, Shapes t) {
        auto &predicate=w.m.code[middle(x.b)];
        bool bytes=x.def==Position;
        if (x.count!=2 || !t.position(t.get(x.type)) ||
            (bytes ? !t.core(t.source(x.a),ByteIter) || predicate.op!=Closure || predicate.count
                   : !t.string(t.adjusted(x.a)) || predicate.op!=Literal ||
                        t.source(x.b).tag!=2 || predicate.a>127)) {
            f.failure=95; return;
        }
        imm(9,0);
        U loop=f.count;
        pair(11,x.a);
        imm(10,0);
        emit(0xeb0c013f); // cmp x9,x12
        U exhausted=f.count; emit(0x54000002); // b.hs
        emit(0x38696960); // ldrb w0,[x11,x9]
        if (bytes) {
            save(9,w.local(x.dst));
            imm(1,0); call(predicate.def);
            load(9,w.local(x.dst));
            cmp(0,0);
        } else cmp(0,predicate.a);
        imm(10,1);
        U found=f.count; emit(0x54000000|(bytes ? Different : Equal));
        emit(0x91000529); // add x9,x9,#1
        emit(0x14000000|((loop-f.count)&0x03ffffff));
        branchLocal(exhausted);
        branchLocal(found);
    }
    MIR_HD void prefix(const Instruction &x, Shapes t) {
        auto &lit=w.m.code[middle(x.b)];
        if (x.count!=2 || !t.string(t.adjusted(x.a)) || lit.op!=String ||
            !starts(w.q.text(lit.a),"Str(\"")) { f.failure=95; return; }
        auto s=w.q.text(lit.a)+5;
        U len=0;
        while (len<8 && s[len] && s[len]!='"' && s[len]!='\\' && U(s[len])<128) ++len;
        if (!equal(s+len,"\", Cooked)")) { f.failure=95; return; }
        pair(11,x.a);
        zero();
        cmp(12,len);
        U shortInput=f.count; emit(0x54000003); // b.lo
        imm(9,1);
        for (U j=0; j<len; ++j) {
            emit(0x3940016d|(j<<10)); // ldrb w13,[x11,#j]
            cmp(13,s[j]); cset(13,Equal);
            emit(0x8a0d0129); // and x9,x9,x13
        }
        branchLocal(shortInput);
    }
    MIR_HD void slice(const Instruction &x, Shapes t) {
        if (x.count!=2 || !t.string(t.adjusted(x.a)) || !t.span(t.adjusted(x.b),From) ||
            !t.string(t.adjusted(x.site))) { f.failure=95; return; }
        pair(9,x.a); load(11,w.local(x.b));
        emit(0xeb0b014a); // subs x10,x10,x11
        emit(0x54000042); // b.hs +8
        emit(0xd4200000); // str range out of bounds
        emit(0x8b0b0129); // add x9,x9,x11
        U end=f.count; emit(0xb400000a);
        emit(0x3940012d); // ldrb w13,[x9]
        emit(0x53067dad); // lsr w13,w13,#6
        cmp(13,2);
        emit(0x54000041); // b.ne +8
        emit(0xd4200000); // str range starts inside a codepoint
        branchLocal(end);
    }
    MIR_HD void external(const Instruction &x, Shapes t) {
        auto a=t.adjusted(x.a), source=t.source(x.a), r=t.get(x.type);
        if ((x.crate==1 && x.def==BeginPanic) || (x.crate==2 && x.def==Panic)) {
            if (x.count!=1 || !t.string(a) || r.tag!=7) f.failure=95;
            emit(0xd4200000); return;
        }
        if (x.crate!=2) { f.failure=95; return; }
        switch (x.def) {
        case Map: map(x,t); return;
        case CallMut: callMut(x,t); return;
        case Position: case Find: search(x,t); return;
        case StartsWith: prefix(x,t); return;
        case Slice: slice(x,t); return;
        case MaxByte:
            if (x.count || !t.byte(r)) { f.failure=95; return; }
            imm(9,255); imm(10,0); return;
        case MapErr:
            if (!t.byte(t.arg(r,0))) break;
            if (x.count!=2 || !t.escaped(a) || !t.byte(t.arg(a,0)) ||
                !t.core(r,Result) || !t.tuple(t.arg(r,1))) { f.failure=95; return; }
            pair(9,x.a); pair(11,x.b);
            {
                U done=f.count; emit(0xb400000a);
                mov(0,9); imm(1,0);
                callback(x);
                mov(9,0); emit(0x9100042a); // add x10,x1,#1
                branchLocal(done);
            }
            return;
        case UnwrapOr:
            if (x.count!=2 || !t.position(a) || !t.index(t.adjusted(x.b))) { f.failure=95; return; }
            pair(9,x.a); load(11,w.local(x.b)); cmp(10,0);
            emit(0x9a890169); // csel x9,x11,x9,eq
            imm(10,0); return;
        case Next:
            if (t.core(source,CharIter) && x.count==1 && t.optionChar(r)) {
                auto &receiver=w.m.code[middle(x.a)];
                if (receiver.op==Place) address(9,receiver.a);
                else if (receiver.op==Call && receiver.crate==2 && receiver.def==Clone) address(9,x.a);
                else { f.failure=95; return; }
                advance(); return;
            }
            break;
        case AsStr:
            if (x.count==1 && source.tag==9 && t.core(t.arg(source,1),CharIter) && t.string(r)) {
                load(11,w.local(x.a));
                emit(0xa9402969); // ldp x9,x10,[x11]
                emit(0xcb09014a); // sub x10,x10,x9
                return;
            }
            break;
        case Clone: case Bytes:
            if (x.count!=1 || (x.def==Clone ? !t.core(source,CharIter) || !t.core(r,CharIter)
                                              : !t.string(a) || !t.core(r,ByteIter))) {
                f.failure=95; return;
            }
            pair(9,x.a); return;
        case Empty:
            if (x.count!=1 || !t.string(a)) { f.failure=95; return; }
            load(10,w.local(x.a)+8); cmp(10,0); cset(9,Equal); imm(10,0); return;
        case LenUtf8: {
            if (x.count!=1 || source.tag!=2 || !t.index(r)) { f.failure=95; return; }
            load(11,w.local(x.a)); imm(9,1);
            constexpr U bounds[]={127,2047,65535};
            for (U bound : bounds) {
                cmp(11,bound); cset(12,Higher);
                emit(0x8b0c0129); // add x9,x9,x12
            }
            imm(10,0); return;
        }
        }
        invoke(x);
    }
    MIR_HD void choose(U pc) {
        auto &x=w.m.code[pc];
        Shapes t{{w.q}};
        f.count=f.links=f.failure=0;
        switch (x.op) {
        case Input: {
            auto owner=w.q.body(body);
            if (owner.def==owner.root || !adapter(w.q,w.m.code[middle(owner.item)])) return lower(pc);
            return incoming(x);
        }
        case Call:
            if (!x.crate) return lower(pc);
            external(x,t); break;
        case Closure:
            if (!adapter(w.q,x)) return lower(pc);
            adapt(x); break;
        case Borrow:
            if (x.a==x.dst || x.b!=Mutable || !adapter(w.q,w.m.code[middle(x.a)])) return lower(pc);
            pair(9,x.a); break;
        case Upvar:
            if (x.extra!=Mutable) return lower(pc);
            if (x.b || !t.callbackRef(t.source(x.a))) { f.failure=95; return; }
            load(11,8);
            emit(0xa9402969); // ldp x9,x10,[x11]
            break;
        case Aggregate:
            if (x.crate!=2 || (x.def!=Span && x.def!=From)) return lower(pc);
            if (!t.span(t.get(x.type),x.def) || x.count!=(x.def==Span ? 2u : 1u)) {
                f.failure=95; return;
            }
            load(9,w.local(x.a));
            if (x.def==Span) load(10,w.local(x.b)); else imm(10,0);
            break;
        case Field:
            if (x.b>1 || !t.span(t.source(x.a))) { f.failure=95; return; }
            load(9,w.local(x.a)+8*x.b); imm(10,0); break;
        case Binary:
            if (x.extra!=Add || !t.index(t.get(x.type))) return lower(pc);
            load(9,w.local(x.a)); load(11,w.local(x.b));
            emit(0x8b0b0129); imm(10,0); break; // add x9,x9,x11
        case Deref:
            if (x.a==x.dst) return lower(pc);
            if (!t.core(t.get(x.type),CharIter) || !t.core(t.arg(t.source(x.a),1),CharIter)) {
                f.failure=95; return;
            }
            // Preserve the address for assignment through &mut Chars.
            pair(9,x.a); break;
        case Assign:
            if (w.m.code[middle(x.a)].op!=Deref) return lower(pc);
            if (!t.core(t.source(x.b),CharIter)) { f.failure=95; return; }
            load(11,w.local(x.a)); pair(9,x.b);
            emit(0xa9002969); // stp x9,x10,[x11]
            zero(); break;
        case Constant:
            if (x.crate!=2 || x.def!=Absent || !t.position(t.get(x.type))) return lower(pc);
            zero(); break;
        case String: {
            // Inline prefix constants and abort-only panic messages have
            // no escaping address. Reject all other string literal users.
            auto &use=w.m.code[middle(w.q.node(x.site).parent)];
            if (use.op!=Call || !((use.crate==2 && (use.def==StartsWith || use.def==Panic))
                || (use.crate==1 && use.def==BeginPanic))) { f.failure=95; return; }
            jump(x.next); return;
        }
        case Never: emit(0xd4200000); return;
        default: return lower(pc);
        }
        store(x.dst);
        jump(x.next);
    }
};
} // namespace callbacks
