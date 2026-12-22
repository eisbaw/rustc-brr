#pragma once
#include "visit.cuh"

namespace parallel {
// Maintain the baseline error ordering: first selection error, invalid
// entry, then first invalid edge. Do not lose the originating loan error
// if an earlier branch points at a fragment which failed to compile.
constexpr U BadEntry=MaxPCs, BadEdge=MaxPCs+1;
MIR_HD inline U validate(Work w, U b, U pc, U k) {
    auto &frag=w.fragments[pc];
    if (frag.failure) return k;
    for (U j=0; j<frag.links; ++j) {
        auto edge=frag.edge[j];
        U t=edge.target;
        if (edge.offset>=frag.count ||
            (t<w.m.slots ? w.seen[t]!=b+1 || !w.fragments[t].count
                         : t-w.m.slots>=w.q.l.bodies || !w.plan->live[t-w.m.slots]))
            return BadEdge+k;
    }
    return None;
}
MIR_HD inline void complete(Work w, U b, U size, U issue) {
    auto &r=w.reach[b];
    U entry=w.skip(w.m.fn[b].entry);
    if ((!entry || !w.fragments[entry].count) && issue>BadEntry) issue=BadEntry;
    if (issue==None) { r.words=size; return; }
    r.error=90;
    if (issue!=BadEntry) {
        U pc=r.pcs[issue<BadEntry ? issue : issue-BadEdge];
        if (issue<BadEntry) r.error=w.fragments[pc].failure;
        r.site=w.m.code[pc].site;
    }
}

#ifdef __CUDACC__
constexpr U Threads=256;
__device__ inline U inclusive(U value, U lane) {
    for (U delta=1; delta<Warp; delta*=2) {
        U prev=__shfl_up_sync(Full,value,delta);
        if (lane>=delta) value+=prev;
    }
    return value;
}
__device__ inline void sizeBody(Work w, U b) {
    __shared__ U totals[Threads/Warp], issue;
    U tid=threadIdx.x;
    if (w.out->error || !w.plan->live[b]) return;
    auto &r=w.reach[b];
    if (!tid) issue=None;
    U start=Prefix;
    U lane=tid%Warp, warp=tid/Warp;
    __syncthreads();
    for (U base=0; base<r.count; base+=Threads) {
        U k=base+tid;
        U pc=k<r.count ? r.pcs[k] : 0;
        U count=pc ? w.fragments[pc].count : 0;
        U end=inclusive(count,lane);
        if (pc) {
            U err=validate(w,b,pc,k);
            if (err!=None) atomicMin(&issue,err);
        }
        if (lane==Warp-1) totals[warp]=end;
        __syncthreads();
        if (!warp) {
            U value=inclusive(lane<Threads/Warp ? totals[lane] : 0,lane);
            if (lane<Threads/Warp) totals[lane]=value;
        }
        __syncthreads();
        if (pc) w.fragments[pc].offset=start+(warp ? totals[warp-1] : 0)+end-count;
        start+=totals[Threads/Warp-1];
        __syncthreads();
    }
    if (!tid) complete(w,b,start,issue);
}
__global__ void sizeBodies(Work w) { sizeBody(w,blockIdx.x); }
#else
inline void sizeBodies(Work w, U b) {
    auto &r=w.reach[b];
    U start=Prefix, issue=None;
    for (U k=0; k<r.count; ++k) {
        U pc=r.pcs[k];
        issue=std::min(issue,validate(w,b,pc,k));
        w.fragments[pc].offset=start;
        start+=w.fragments[pc].count;
    }
    complete(w,b,start,issue);
}
#endif
} // namespace parallel
