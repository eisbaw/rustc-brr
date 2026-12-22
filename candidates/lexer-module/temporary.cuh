#pragma once
#include "../lexer-parallel/visit.cuh"

namespace module_checks {
using namespace native;

enum Cause : U { Operand, CaptureRef, GuardPlace, GuardBinding };
struct Region {
    U origin, span, start, last, cause, base, mode;
};

// Treat one expression evaluation as the extent of its temporary operands.
// This relies on the module's value-returning call signatures. Returning a
// reference into a temporary argument would require a longer extent.
struct Temporaries {
    static constexpr U Limit=64;
    Region loan[Limit];
    U count, error;
    U active[MaxPCs][2];
    parallel::Range range;

    MIR_HD void add(Region value) {
#ifdef __CUDA_ARCH__
        U j=atomicAdd(&count,1);
#else
        U j=count++;
#endif
        if (j<Limit) loan[j]=value;
    }

    MIR_HD static bool within(Image q,U site,U root) {
        while (q.node(site).local && site!=root) site=q.node(site).parent;
        return site==root;
    }
    MIR_HD static bool guarded(Image q,U pat,U site) {
        U arm=q.node(pat).parent;
        if (q.kind(arm,"Pat")) arm=q.node(arm).parent;
        if (!q.kind(arm,"Arm") || q.args(arm).count!=3) return false;
        U guard=q.child(arm,1);
        return within(q,site,guard);
    }
    MIR_HD static bool shared(Type t) { return t.tag==9 && !t.aux; }
    MIR_HD static bool significant(Work w,U pc) {
        auto q=w.q;
        auto &x=w.m.code[pc];
        if (x.b!=Shared) return true;
        auto &p=w.m.code[middle(x.a)];
        // Pinned MIR ignores borrows through shared references. A borrow
        // *of* a reference slot (e.g. derived Eq) is still significant.
        auto &prev=w.m.code[pc-1];
        if (x.a==x.dst && prev.op==Deref && prev.site==x.a && shared(q.type(p.type))) return false;
        if (p.op==Field && shared(q.type(q.site(p.a).type))) return false;
        if (p.op==Place && guarded(q,p.a,x.site)) return false;
        if (p.op==Upvar || q.op(x.a,"Index")) return false;
        if (p.op==String) return false;
        // A constructor from literal fields is promoted before MIR borrowck.
        if (p.op==Aggregate && p.count) {
            for (U j=0;j<p.count;++j) if (!q.op(q.child(x.a,j+1),"Lit")) return true;
            return false;
        }
        return true;
    }
    MIR_HD void generate(Work w,U pc) {
        auto q=w.q;
        auto &x=w.m.code[pc];
        U parent=q.node(x.site).parent;
        if (x.op==Borrow) {
            if (q.kind(parent,"LetStmt") || !significant(w,pc)) return;
            auto &p=w.m.code[middle(x.a)];
            U base=p.op==Place ? p.a : None;
            add({pc,x.site,x.next,middle(parent),Operand,base,x.b});
        } else if (x.op==Closure) {
            if (q.op(parent,"AddrOf")) parent=q.node(parent).parent;
            for (U k=0;k<x.count;++k) {
                auto c=q.capture(x.first+k);
                if (c.use==Shared || c.use==Mutable)
                    add({pc,x.site,x.next,middle(parent),CaptureRef,c.base,c.use});
            }
        } else if (x.op==Branch && q.kind(x.site,"Arm")) {
            U pat=q.child(x.site,0), test=begin(q.child(x.site,1));
            U value=q.child(parent,0);
            auto &p=w.m.code[middle(value)];
            add({pc,value,test,pc,GuardPlace,p.op==Place ? p.a : None,Shared});
            bool tuple=q.op(pat,"Tuple");
            U n=tuple ? q.args(pat).count : 1;
            for (U j=0;j<n;++j) {
                U item=tuple ? q.child(pat,j) : pat;
                if (q.op(item,"Binding")) add({pc,item,test,pc,GuardBinding,item,Shared});
            }
        }
    }

    // One lane follows one loan, so the bit being set also serves as its
    // visited set. Nested evaluation branches can have distinct successors.
    MIR_HD bool propagate(Work w,U j) {
        auto r=loan[j];
        U stack[8], top=0, pc=r.start, bit=1u<<(j%32);
        bool reached=false;
        for (;;) {
            // The exhaustive-match failure sink consumes no references.
            // NLL ends pending formatter receiver loans before this trap.
            if (pc && w.m.code[pc].op==Unreachable) pc=0;
            // Short-circuiting may thread a guard directly into a body
            // or the next arm, bypassing its final branch instruction.
            if (pc && pc!=r.last && (r.cause==GuardPlace || r.cause==GuardBinding) &&
                !within(w.q,w.m.code[pc].site,w.m.code[r.start].site)) pc=0;
            if (pc) {
                U pos=range.local(pc);
                if (pos>=MaxPCs) return false;
                U *mask=&active[pos][j/32];
#ifdef __CUDA_ARCH__
                U before=atomicOr(mask,bit);
#else
                U before=*mask;
                *mask|=bit;
#endif
                if (!(before&bit)) {
                    if (pc==r.last) reached=true;
                    else {
                        auto &x=w.m.code[pc];
                        // Temporaries have no destructor on the unwind path.
                        if (x.other) {
                            if (top==8) return false;
                            stack[top++]=x.other;
                        }
                        pc=x.next;
                        continue;
                    }
                }
            }
            if (!top) return reached;
            pc=stack[--top];
        }
    }
    MIR_HD U conflict(U j) const {
        auto a=loan[j];
        if (a.cause!=Operand || a.base==None) return 0;
        U row=range.local(a.origin);
        for (U k=0;k<count;++k) {
            if (!(active[row][k/32]&(1u<<(k%32)))) continue;
            auto b=loan[k];
            if (a.base!=b.base) continue;
            if (a.mode!=Shared && b.mode!=Shared) return 499;
            if (a.mode==Mutable || b.mode==Mutable) return 502;
            // A reservation permits reads only until activation.
            if (a.last==b.last && (a.mode==TwoPhase || b.mode==TwoPhase)) return 502;
        }
        return 0;
    }
};
MIR_HD inline void checkTemps(Work w,U b,Temporaries &t,U lane,U stride) {
    auto &r=w.reach[b];
    if (!lane) {
        parallel::Visit v;
        v.start(w,b);
        t.range=v.range;
        t.count=0;
        t.error=None;
    }
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    for (U i=lane;i<r.count;i+=stride) t.generate(w,r.pcs[i]);
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (t.count>t.Limit) {
        if (!lane) r.error=90;
        return;
    }
    if (!t.count) return;
    for (U i=lane;i<=t.range.count;i+=stride) t.active[i][0]=t.active[i][1]=0;
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    bool failed=false;
    for (U j=lane;j<t.count;j+=stride) failed|=!t.propagate(w,j);
#ifdef __CUDA_ARCH__
    failed=__syncthreads_or(failed);
#endif
    if (failed) {
        if (!lane) r.error=95;
        return;
    }
    for (U j=lane;j<t.count;j+=stride) {
        U code=t.conflict(j);
        if (!code) continue;
        U key=t.loan[j].span*1024+code;
#ifdef __CUDA_ARCH__
        atomicMin(&t.error,key);
#else
        t.error=std::min(t.error,key);
#endif
    }
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (!lane && t.error!=None) { r.error=t.error%1024; r.site=t.error/1024; }
}
} // namespace module_checks
