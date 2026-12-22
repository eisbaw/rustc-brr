#pragma once
#include "../lexer-parallel/visit.cuh"

namespace module_checks {
using namespace native;

// Liveness at the points of the actual lowered graph. One bit per local
// initialized by a direct borrow. Indirect reborrows, autoref and captures
// have additional stock regions and are counted separately in the oracle.
struct Loans {
    U count, origin[32], binding[32], live[MaxPCs];
    parallel::Range range;

    MIR_HD void start(Work w,U b) {
        auto &r=w.reach[b];
        count=0;
        parallel::Visit v;
        v.start(w,b);
        range=v.range;
        if (v.error) { r.error=v.error; return; }
        for (U j=0;j<r.count;++j) {
            U pc=r.pcs[j];
            auto &x=w.m.code[pc];
            if (x.op!=Borrow || x.a==x.dst || w.m.code[middle(x.a)].op!=Place) continue;
            U stmt=w.q.node(x.site).parent;
            if (!w.q.kind(stmt,"LetStmt")) continue;
            U pat=w.q.child(w.q.node(stmt).parent,0);
            if (!w.q.op(pat,"Binding") || count==32) { r.error=95; r.site=x.site; return; }
            origin[count]=pc;
            binding[count++]=pat;
        }
    }

    MIR_HD U transfer(Work w,U pc,U out) const {
        auto &x=w.m.code[pc];
        for (U j=0;j<count;++j) {
            U var=binding[j];
            if (x.op==Bind && x.dst==var) out&=~(1u<<j);
            if (w.use(x,var)) out|=1u<<j;
            if (x.op==Closure)
                for (U k=0;k<x.count;++k)
                    if (w.q.capture(x.first+k).base==var) out|=1u<<j;
        }
        return out;
    }
    MIR_HD U conflicts(Work w,U pc) const {
        auto &x=w.m.code[pc];
        if (x.op!=Borrow || x.a==x.dst) return 0;
        auto &place=w.m.code[middle(x.a)];
        if (place.op!=Place) return 0;
        for (U j=0;j<count;++j) {
            if (!(live[range.local(pc)]&(1u<<j)) || origin[j]==pc) continue;
            auto &prior=w.m.code[origin[j]];
            if (w.m.code[middle(prior.a)].a!=place.a) continue;
            if (prior.b==Mutable && x.b==Mutable) return 499;
            if (prior.b==Mutable || x.b==Mutable) return 502;
        }
        return 0;
    }
    MIR_HD U get(U pc) {
#ifdef __CUDA_ARCH__
        return atomicOr(live+range.local(pc),0);
#else
        return live[range.local(pc)];
#endif
    }
    MIR_HD bool propagate(Work w,U pc) {
        auto &x=w.m.code[pc];
        U bits=transfer(w,pc,get(x.next)|get(x.other)|get(x.unwind));
        U &row=live[range.local(pc)];
#ifdef __CUDA_ARCH__
        return bits & ~atomicOr(&row,bits);
#else
        U before=row;
        row|=bits;
        return before!=row;
#endif
    }
};

// Check synchronous unwind edges before admitting the object. Only the
// observed destructor-free cleanup shape can transparently propagate.
MIR_HD inline void checkBody(Work w,U b,Loans &loans,U lane,U stride) {
    auto &r=w.reach[b];
    auto &f=w.m.fn[b];
    if (r.error) return;
    // Validate independent sites in parallel. Only bodies with stored
    // references need an origin table and a dataflow fixed point.
    bool stored=false;
    U bad=None;
    for (U i=lane;i<r.count;i+=stride) {
        auto &x=w.m.code[r.pcs[i]];
        if (x.body!=f.def || (x.op==Call && (!x.unwind || x.unwind!=f.cleanup ||
            w.m.code[x.unwind].op!=Resume || w.m.code[x.unwind].body!=f.def))) {
            if (i<bad) bad=i;
        }
        stored|=x.op==Borrow && x.a!=x.dst && w.q.kind(w.q.node(x.site).parent,"LetStmt");
    }
#ifdef __CUDA_ARCH__
    __shared__ U firstBad;
    if (!lane) firstBad=None;
    __syncthreads();
    if (bad!=None) atomicMin(&firstBad,bad);
    stored=__syncthreads_or(stored);
    bad=firstBad;
#endif
    if (bad!=None) {
        if (!lane) { r.error=95; r.site=w.m.code[r.pcs[bad]].site; }
        return;
    }
    if (!stored) return;
    if (!lane) loans.start(w,b);
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (r.error) return;
    if (loans.count) {
        for (U i=lane;i<=loans.range.count;i+=stride) loans.live[i]=0;
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        bool changed;
        do {
            changed=false;
            for (U i=lane;i<r.count;i+=stride)
                changed |= loans.propagate(w,r.pcs[r.count-1-i]);
#ifdef __CUDA_ARCH__
            changed=__syncthreads_or(changed);
#endif
        } while (changed);
    }
    if (lane) return;
    for (U i=0;i<r.count;++i) {
        auto &x=w.m.code[r.pcs[i]];
        if (loans.count) {
            U error=loans.conflicts(w,r.pcs[i]);
            if (error) { r.error=error; r.site=x.site; return; }
        }
    }
}
#ifdef __CUDACC__
__global__ void obligations(Work w) {
    __shared__ Loans loans;
    checkBody(w,blockIdx.x,loans,threadIdx.x,blockDim.x);
}
#endif
struct Analysis {
    static size_t extraBytes(Layout) { return 0; } // block-local scratch only
    void run(Work w) {
#ifdef __CUDACC__
        obligations<<<w.q.l.bodies,64>>>(w);
#else
        Loans loans;
        for (U b=0;b<w.q.l.bodies;++b) checkBody(w,b,loans,0,1);
#endif
    }
};
} // namespace module_checks
