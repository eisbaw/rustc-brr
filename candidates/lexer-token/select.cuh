#pragma once
#include "graph.cuh"

namespace token {
// Pinned core item identities in this compiler pair.
enum CoreItem : U {
    Clone=3789, IsDigit=7115, Nth=11329, Unwrap=12121, UnwrapOr=12122,
    Panic=12561, IsErr=13206, Empty=48190
};

// Registers x0..x6 carry packed arguments and results. x9..x15 are
// temporaries. Stack slots are addressed by dense owner-local HIR ID.
// Reuse the UTF-8 decoder, branch fixups and scalar opcodes.
struct Select : Selector<Context> {
    MIR_HD void transfer(U reg, U site, U index, bool storeWord) {
        U offset=w.local(site)+8*index;
        U base=31;
        if (offset>=32768) {
            emit(0x914023f1); // add x17,sp,#8,lsl #12
            base=17;
            offset-=32768;
        }
        emit((storeWord ? 0xf9000000 : 0xf9400000)|((offset/8)<<10)|(base<<5)|reg);
    }
    MIR_HD void get(U reg, U site, U index=0) { transfer(reg,site,index,false); }
    MIR_HD void read(U reg, U site, U count, U first=0) {
        if (!count || count+first>7) { f.failure=95; return; }
        for (U j=0; j<count; ++j) get(reg+j,site,first+j);
    }
    MIR_HD void write(U reg, U site, U count) {
        if (!count || count>7) { f.failure=95; return; }
        for (U j=0; j<count; ++j) transfer(reg+j,site,j,true);
    }
    MIR_HD void zeros(U reg, U count) {
        for (U j=0; j<count; ++j) mov(reg+j,31);
    }
    MIR_HD void finish(U site) {
        if (site) read(0,site,w.words(site));
        if (body==w.plan->root) {
            if (!site || w.words(site)!=7) { f.failure=95; return; }
            load(17,8);
            for (U i=0; i<7; ++i) emit(0xf9000220|(i<<10)|i);
        }
        epilogueFrame();
    }
    MIR_HD void epilogueFrame() {
        load(30,0);
        imm(16,w.reach[body].frame);
        emit(0x8b3063ff);
        emit(0xd65f03c0);
    }
    MIR_HD void aggregate(const Instruction &x, U width) {
        if (!width || width>7) { f.failure=95; return; }
        if (x.crate==2 && (x.def==Ok || x.def==Err || x.def==Some) && x.count==1) {
            get(9,x.a);
            imm(10,x.def!=Ok);
            return;
        }
        if (x.crate) { f.failure=95; return; }
        U used=0;
        if (x.extra!=None) { imm(9,x.extra); ++used; }
        for (U j=0; j<x.count; ++j) {
            U site=w.q.p[w.q.l.edge+x.first+j];
            // Only declaration-order initializers have a sequential layout.
            if (x.def && w.q.typed(site)[8]!=j+1) { f.failure=95; return; }
            U n=w.words(site);
            if (!n || used+n>width) { f.failure=95; return; }
            read(9+used,site,n);
            used+=n;
        }
        zeros(9+used,width-used);
    }
    MIR_HD void invoke(const Instruction &x) {
        U b=w.find(x.def);
        if (b==None || x.count!=w.q.body(b).params || x.count>2) {
            f.failure=95; return;
        }
        U reg=0;
        for (U j=0; j<x.count; ++j) {
            U arg=w.q.p[w.q.l.edge+x.first+j];
            U n=w.words(paramSite(w.q,w.q.body(b),j));
            if (!n || reg+n>7) { f.failure=95; return; }
            // Method receiver requiring an implicit borrow of a temporary.
            if (n==1 && w.words(arg)==3 && w.type(arg).def==w.meta->record.cursor)
                address(reg,arg);
            else if (n==w.words(arg)) read(reg,arg,n);
            else { f.failure=95; return; }
            reg+=n;
        }
        call(x.def);
        write(0,x.dst,w.words(x.dst));
    }
    MIR_HD void xid(U pc, const Instruction &x) {
        if (x.count!=1 || (x.def!=Start && x.def!=Continue) ||
            w.type(x.a).tag!=2 || w.type(x.site).tag!=1) { f.failure=95; return; }
        get(0,x.a);
        auto &slot=w.meta->xid[x.def-Start];
#ifdef __CUDA_ARCH__
        if (atomicCAS(&slot.pc,0u,pc)) { f.failure=95; return; }
#else
        if (slot.pc) { f.failure=95; return; }
        slot.pc=pc;
#endif
        slot.instruction=f.count;
        emit(0x94000000); // R_AARCH64_CALL26
        mov(9,0);
    }
    MIR_HD void intrinsicCall(const Instruction &x) {
        auto ty=w.type(x.a);
        auto out=w.type(x.site);
        Types t{w.q};
        bool two=x.def==Nth || x.def==UnwrapOr || x.def==IsDigit;
        if (x.count!=(two ? 2u : 1u)) { f.failure=95; return; }
        switch (x.def) {
        case Empty: case Length: case Chars:
            if (!t.string(ty)) { f.failure=95; return; }
            read(9,x.a,2);
            if (x.def==Chars) emit(0x8b0a012a); // end
            else if (x.def==Length) mov(9,10);
            else { cmp(10,0); cset(9,Equal); }
            break;
        case AsStr: case Clone: case Next:
            // Projected cursor fields retain the address of the iterator.
            if (!t.core(ty,47451) || w.m.code[middle(x.a)].op!=Field) {
                f.failure=95; return;
            }
            get(9,x.a);
            if (x.def==Next) advance();
            else {
                emit(0xa9402929); // ldp x9,x10,[x9]
                if (x.def==AsStr) emit(0xcb09014a);
            }
            break;
        case Nth: {
            if (!t.core(ty,47451) || w.m.code[middle(x.a)].op!=Call ||
                !t.optionChar(out)) { f.failure=95; return; }
            address(0,x.a); get(1,x.b);
            U loop=f.count;
            mov(9,0);
            advance();
            U empty=f.count; emit(0xb400000a);
            U found=f.count; emit(0xb4000001);
            emit(0xd1000421);
            emit(0x14000000|((loop-f.count)&0x03ffffff));
            branchLocal(empty); branchLocal(found);
            break;
        }
        case Unwrap: case UnwrapOr:
            if (!t.optionChar(ty)) { f.failure=95; return; }
            read(9,x.a,2);
            if (x.def==Unwrap) {
                emit(0xb500004a); // cbnz x10,ok
                emit(0xd4200000); // abort on None
            } else {
                get(11,x.b); cmp(10,0);
                emit(0x9a890169); // csel x9,x11,x9,eq
            }
            break;
        case IsDigit: {
            auto &base=w.m.code[middle(x.b)];
            if (ty.tag!=2 || base.op!=Literal || base.a!=10) { f.failure=95; return; }
            get(9,x.a); emit(0x5100c129); // sub w9,w9,#48
            cmp(9,9); cset(9,AtMost);
            break;
        }
        case IsErr:
            if (!t.core(ty,45239)) { f.failure=95; return; }
            get(9,x.a,1); break;
        case TryBranch:
            if (!t.optionChar(ty) || !t.core(out,40887)) { f.failure=95; return; }
            read(9,x.a,2); break; // payload and present flag
        case FromResidual:
            if (!t.core(ty,44817) || !t.optionChar(out)) { f.failure=95; return; }
            zeros(9,2); break;
        default: f.failure=95;
        }
    }
    MIR_HD void arithmetic(U op, U site) {
        if (op==Add && w.type(site).tag==4 && !w.type(site).aux)
            emit(0x8b0b0129); // usize addition
        else binary(op);
    }
    MIR_HD void lowerToken(U pc) {
        f.count=f.links=f.failure=0;
        if (w.skip(pc)!=pc) return;
        auto &x=w.m.code[pc];
        U n=w.words(x.dst);
        switch (x.op) {
        case Input: {
            if (x.a>1) { f.failure=95; return; }
            U reg=x.a ? w.words(paramSite(w.q,w.q.body(body),0)) : 0;
            if (reg+n>7) { f.failure=95; return; }
            write(reg,x.dst,n); jump(x.next); return;
        }
        case Unit: zeros(9,n); break;
        case Constant:
            if (!x.crate && x.def==w.meta->constant) imm(9,w.meta->scalar);
            else if (!x.crate && x.extra!=None && n) { imm(9,x.extra); zeros(10,n-1); }
            else { f.failure=95; return; }
            break;
        case Literal:
            if (x.b) { f.failure=95; return; }
            imm(9,x.a); break;
        case PatternPlace:
            if (x.extra) { f.failure=95; return; }
            read(9,x.a,n,x.b==None ? 0 : x.b); break;
        case Bind: case Place: case Copy: case Join: read(9,x.a,n); break;
        case Move:
            f.failure=w.moved(w.reach[body],x);
            read(9,x.a,n); break;
        case Borrow:
            if (x.b!=Mutable) { f.failure=95; return; }
            if ((f.failure=w.overlap(w.reach[body],x))) return;
            address(9,w.m.code[middle(x.a)].a);
            break;
        case Field: {
            auto parent=Types{w.q}.arg(w.type(x.a),1);
            if (parent.crate || parent.def!=w.meta->record.cursor) { f.failure=95; return; }
            get(9,x.a);
            if (x.b==0 && n==1) emit(0xf9400129); // ldr x9,[x9]
            else if (x.b==1 && x.flags==Place && n==2) {
                emit(0x91002129); // add x9,x9,#8
                n=1;
            } else { f.failure=95; return; }
            break;
        }
        case Aggregate: aggregate(x,n); break;
        case Unary:
            if (x.extra!=Not) { f.failure=95; return; }
            get(9,x.a); cmp(9,0); cset(9,Equal); break;
        case Binary:
            get(9,x.a); get(11,x.b); arithmetic(x.extra,x.a); break;
        case Assign: case AssignOp: {
            auto &dst=w.m.code[middle(x.a)];
            if (dst.op!=Place || w.words(dst.a)!=1) { f.failure=95; return; }
            if (x.op==Assign) get(9,x.b);
            else { get(9,dst.a); get(11,x.b); arithmetic(x.extra,dst.a); }
            write(9,dst.a,1); imm(9,0);
            break;
        }
        case Call:
            if (!x.crate) { invoke(x); jump(x.next); return; }
            if (x.crate==Xid) xid(pc,x);
            else if (x.crate!=2) { f.failure=95; return; }
            else if (x.def==Panic) { emit(0xd4200000); return; }
            else intrinsicCall(x);
            break;
        case Branch:
            get(9,x.a);
            if (x.extra) write(9,x.dst,1);
            cmp(9,0); conditional(x.other,Equal);
            jump(x.next); return;
        case TestVariant:
            if (x.crate!=2 || (x.def!=ContinueTag && x.def!=BreakTag &&
                               x.def!=Some && x.def!=Absent)) { f.failure=95; return; }
            get(9,x.a,1);
            cmp(9,x.def==ContinueTag || x.def==Some);
            conditional(x.other,Different); jump(x.next); return;
        case TestRange:
            if (!x.flags || x.extra<x.b) { f.failure=95; return; }
            get(9,x.a); imm(11,x.b); emit(0xcb0b0129);
            cmp(9,x.extra-x.b);
            conditional(x.other,Higher); jump(x.next); return;
        case TestLiteral:
            get(9,x.a); cmp(9,x.b);
            conditional(x.other,Different); jump(x.next); return;
        case String:
            // Only literal messages passed to aborting panic calls occur here.
            if (w.m.code[w.skip(x.next)].op!=Call || w.m.code[w.skip(x.next)].def!=Panic) {
                f.failure=95; return;
            }
            jump(x.next); return;
        case Return: finish(x.a); return;
        case Never: case Unreachable: case Resume: emit(0xd4200000); return;
        default: f.failure=95; return;
        }
        if (!f.failure) write(9,x.dst,n);
        jump(x.next);
    }
};
} // namespace token
