#pragma once
#include "graph.cuh"

namespace iterator_backend {
// The environment stores a slice by value. Reserve tag 35 (one beyond
// TokenKind::Unknown) for None so even Option<Token> fits seven slots.
constexpr U NoToken=35;
struct Selector : token::Select {
    MIR_HD void slice(const Instruction &x) {
        Types t{w.q};
        if (x.flags!=IndexResult || x.count!=2 || !t.string(w.type(x.a)) ||
            !t.core(w.type(x.b),RangeFrom) || w.type(x.dst).tag!=6) {
            f.failure=95; return;
        }
        read(9,x.a,2);
        get(11,x.b);
        emit(0xeb0a017f); // cmp x11,x10
        emit(0x54000049); // b.ls in_range
        emit(0xd4200000); // bounds failure
        emit(0x8b0b0129); // add x9,x9,x11
        emit(0xeb0b014a); // subs x10,x10,x11
        emit(0x540000a0); // b.eq end (no load at EOF)
        emit(0x39c0012c); // ldrsb w12,[x9]
        emit(0x3101019f); // cmn w12,#64
        emit(0x54000045); // b.pl end
        emit(0xd4200000); // UTF-8 continuation byte
    }
    MIR_HD void returned(U site, bool ctor) {
        if (ctor) {
            if (!Types{w.q}.core(w.type(site),FromFnType)) { f.failure=95; return; }
            read(9,site,2);
            load(17,8);
            emit(0xa9002a29); // stp x9,x10,[x17]
        } else {
            if (!Schema{w}.option(w.type(site))) { f.failure=95; return; }
            read(9,site,7);
            load(17,16);
            for (U j=0; j<7; ++j) emit(0xf9000220|(j<<10)|(9+j));
            cmp(9,NoToken);
            cset(0,Different);
        }
        epilogueFrame();
    }
    // A non-Copy Token can be projected for its Copy length before it
    // moves into Some. Reject other uses and repeated moves.
    MIR_HD bool projectionBeforeMove(const Instruction &x) const {
        auto &r=w.reach[body];
        for (U j=0; j<r.count; ++j) {
            auto &use=w.m.code[r.pcs[j]];
            if (use.site==x.site || !w.use(use,x.a)) continue;
            auto &field=w.m.code[middle(w.q.node(use.site).parent)];
            if (use.op!=Place || field.op!=Field || field.a!=use.site || field.b!=1 ||
                w.q.node(use.site).lo>=w.q.node(x.site).lo) return false;
        }
        return true;
    }
    MIR_HD void lower(U pc) {
        if (body!=w.plan->root && body!=w.meta->callback) { lowerToken(pc); return; }
        f.count=f.links=f.failure=0;
        if (w.skip(pc)!=pc) return;
        auto &x=w.m.code[pc];
        bool ctor=body==w.plan->root;
        Types t{w.q};
        U width=2;
        switch (x.op) {
        case Closure:
            if (!ctor || x.def!=w.q.body(w.meta->callback).def) { f.failure=95; return; }
            read(9,w.meta->capture,2);
            break;
        case Call:
            if (x.crate==2 && x.def==FromFn) {
                if (!ctor || x.count!=1 || x.a!=w.q.body(w.meta->callback).item ||
                    !t.core(w.type(x.dst),FromFnType)) { f.failure=95; return; }
                read(9,x.a,2);
            } else if (x.crate==2 && x.def==IndexStr && !ctor) slice(x);
            else { lowerToken(pc); return; }
            break;
        case Upvar:
            if (ctor || x.a!=w.meta->capture || x.b || x.extra!=4 ||
                !t.string(w.type(x.dst))) { f.failure=95; return; }
            load(17,8);
            emit(0xa9402a29); // ldp x9,x10,[x17]
            break;
        case Field:
            if (!Schema{w}.tokenType(w.type(x.a)) || x.b!=1 || w.type(x.dst).tag!=4 ||
                w.type(x.dst).aux) { f.failure=95; return; }
            get(9,x.a,6);
            width=1;
            break;
        case Move:
            if (!Schema{w}.tokenType(w.type(x.a)) || !projectionBeforeMove(x)) {
                f.failure=382; return;
            }
            width=7;
            read(9,x.a,width);
            break;
        case Aggregate:
            if (x.crate!=2 || x.count!=1) { f.failure=95; return; }
            if (x.def==RangeFrom && w.type(x.a).tag==4 && !w.type(x.a).aux) width=1;
            else if (x.def==Some && Schema{w}.tokenType(w.type(x.a)) &&
                     Schema{w}.option(w.type(x.dst))) width=7;
            else { f.failure=95; return; }
            read(9,x.a,width);
            break;
        case Constant:
            if (x.crate!=2 || x.def!=Absent || !Schema{w}.option(w.type(x.dst))) {
                f.failure=95; return;
            }
            imm(9,NoToken); zeros(10,6); width=7;
            break;
        case Borrow:
            if (x.b!=Shared || !t.string(w.type(x.dst)) ||
                w.m.code[middle(x.a)].flags!=IndexResult) { f.failure=95; return; }
            read(9,x.a,2);
            break;
        case Assign:
            if (ctor || w.m.code[middle(x.a)].op!=Upvar || !t.string(w.type(x.b))) {
                f.failure=95; return;
            }
            read(9,x.b,2);
            load(17,8);
            emit(0xa9002a29); // update captured slice
            imm(9,0); width=1;
            break;
        case Join:
            if (Schema{w}.option(w.type(x.dst)) && Schema{w}.option(w.type(x.a))) width=7;
            else if (!t.core(w.type(x.dst),FromFnType) || !t.core(w.type(x.a),FromFnType)) {
                lowerToken(pc); return;
            }
            read(9,x.a,width);
            break;
        case Return: returned(x.a,ctor); return;
        default: lowerToken(pc); return;
        }
        if (!f.failure) write(9,x.dst,width);
        jump(x.next);
    }
};
} // namespace iterator_backend
