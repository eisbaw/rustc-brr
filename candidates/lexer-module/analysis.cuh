#pragma once
#include "temporary.cuh"

namespace module_checks {
using namespace native;

// A bit names the loan stored by one local binding. This projection
// has single definitions, with a possible new instance on a loop backedge.
struct Stored {
    U count, origin[32], binding[32], root[32], ancestors[32];
    U live[MaxPCs], issued[MaxPCs];
    parallel::Range range;

    MIR_HD U loan(U var) const {
        for (U j=0;j<count;++j) if (binding[j]==var) return j;
        return None;
    }
    // Return the base local and whether access is via a reference.
    MIR_HD U place(Work w,const Instruction &x,bool &indirect) const {
        auto &p=w.m.code[middle(x.a)];
        indirect=p.op==Deref;
        auto &base=indirect ? w.m.code[middle(p.a)] : p;
        if (base.op!=Place) return None;
        if (x.a==x.dst && w.q.type(base.type).tag==9) indirect=true;
        return base.a;
    }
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
            if (x.op!=Borrow || x.a==x.dst) continue;
            U stmt=w.q.node(x.site).parent;
            if (!w.q.kind(stmt,"LetStmt")) continue;
            U pat=w.q.child(w.q.node(stmt).parent,0);
            bool indirect;
            U var=place(w,x,indirect);
            if (!w.q.op(pat,"Binding") || count==32 || var==None) {
                r.error=95; r.site=x.site; return;
            }
            origin[count]=pc;
            binding[count]=pat;
            root[count]=var;
            ancestors[count]=0;
            ++count;
        }
        // Follow dereferences through the defining loans. Do not rely on
        // traversal order, or conflate the slot with the referenced place.
        for (U j=0;j<count;++j) {
            U k=j;
            for (;;) {
                bool indirect;
                root[j]=place(w,w.m.code[origin[k]],indirect);
                if (!indirect || (k=loan(root[j]))==None) break;
                if (ancestors[j]&(1u<<k)) { r.error=95; r.site=binding[j]; return; }
                ancestors[j]|=1u<<k;
            }
        }
    }

    MIR_HD U conflicts(Work w,U pc) const {
        auto &x=w.m.code[pc];
        if (x.op!=Borrow) return 0;
        bool indirect;
        U base=place(w,x,indirect);
        if (base==None) return 0;
        U parent=indirect ? loan(base) : None;
        U row=range.local(pc);
        U active=live[row]&issued[row];
        if (parent!=None) {
            base=root[parent];
            active&=~(ancestors[parent]|(1u<<parent));
        }
        for (U j=0;j<count;++j) {
            if (!(active&(1u<<j)) || root[j]!=base) continue;
            auto &prior=w.m.code[origin[j]];
            // Autoref adjustments encode the rustc borrow kind plus one.
            bool mut=x.a==x.dst ? x.b>1 : x.b==Mutable;
            if (prior.b==Mutable && mut) return 499;
            if (prior.b==Mutable || mut) return 502;
        }
        return 0;
    }
    MIR_HD static U get(U *row) {
#ifdef __CUDA_ARCH__
        return atomicOr(row,0);
#else
        return *row;
#endif
    }
    MIR_HD static bool extend(U *row,U bits) {
        if (!bits) return false;
#ifdef __CUDA_ARCH__
        return bits & ~atomicOr(row,bits);
#else
        U before=*row;
        *row|=bits;
        return before!=*row;
#endif
    }
    MIR_HD bool propagate(Work w,U pc) {
        auto &x=w.m.code[pc];
        U row=range.local(pc), next=range.local(x.next);
        U alt=range.local(x.other ? x.other : x.unwind);
        U demand=get(live+next)|get(live+alt);
        U flow=get(issued+row);
        for (U j=0;j<count;++j) {
            U var=binding[j], bit=1u<<j;
            // Bind generates the new stored loan and ends demand for
            // an earlier iteration's instance at the same binding.
            if (x.op==Bind && x.dst==var) { demand&=~bit; flow|=bit; }
            bool use=w.use(x,var);
            // Evaluating a receiver is not its last use. Its loan and
            // all parent loans must survive through the consuming call.
            if (x.op==Call) for (U k=0;k<x.count;++k) {
                U arg=w.q.p[w.q.l.edge+x.first+k];
                use|=w.use(w.m.code[middle(arg)],var);
            }
            if (x.op==Borrow && x.a!=x.dst) {
                auto &p=w.m.code[middle(x.a)];
                if (p.op==Deref) use|=w.use(w.m.code[middle(p.a)],var);
            }
            if (use) demand|=bit|ancestors[j];
            if (x.op==Closure)
                for (U k=0;k<x.count;++k)
                    if (w.q.capture(x.first+k).base==var) demand|=bit|ancestors[j];
        }
        bool changed=extend(live+row,demand);
        if (next) changed|=extend(issued+next,flow);
        if (alt) changed|=extend(issued+alt,flow);
        return changed;
    }
};

// Check synchronous unwind edges before admitting the object. Only the
// observed destructor-free cleanup shape can transparently propagate.
MIR_HD inline void checkStored(Work w,U b,Stored &loans,U lane,U stride) {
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
        if (x.op==Borrow && x.a!=x.dst && x.b==Mutable) {
            auto &place=w.m.code[middle(x.a)];
            if (place.op==Deref && Temporaries::shared(w.q.type(w.q.site(place.a).type)))
                bad=i<bad ? i : bad;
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
        if (!lane) {
            auto &x=w.m.code[r.pcs[bad]];
            r.error=x.op==Borrow && x.body==f.def ? 596 : 95;
            r.site=x.site;
        }
        return;
    }
    if (!stored) return;
    if (!lane) loans.start(w,b);
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (r.error) return;
    if (loans.count) {
        for (U i=lane;i<=loans.range.count;i+=stride) loans.live[i]=loans.issued[i]=0;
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
union Loans { Stored stored; Temporaries temps; };
MIR_HD inline void checkBody(Work w,U b,Loans &scratch,U lane,U stride) {
    checkStored(w,b,scratch.stored,lane,stride);
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (!w.reach[b].error) checkTemps(w,b,scratch.temps,lane,stride);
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
