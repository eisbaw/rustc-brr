#include "index.cuh"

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
__global__ void collect(Context w) { gather(w,blockIdx.x,threadIdx.x,Warp); }
__global__ void requests(Context w, bool all, bool missing) {
    __shared__ Queue q;
    discover(w,q,threadIdx.x,Warp,all,missing);
}
__global__ void select(Context w) {
    U pc=blockIdx.x*blockDim.x+threadIdx.x;
    if (pc<w.m.slots && !w.out->error) w.selectPC(pc);
}

constexpr U Threads=256;
__device__ inline U inclusive(U value, U lane) {
    for (U delta=1; delta<Warp; delta*=2) {
        U prev=__shfl_up_sync(Full,value,delta);
        if (lane>=delta) value+=prev;
    }
    return value;
}
__global__ void sizeBodies(Work w) {
    __shared__ U totals[Threads/Warp], issue;
    U b=blockIdx.x, tid=threadIdx.x;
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
__global__ void linkObject(Work w) { layout(w); }
__global__ void encode(Work w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) publish(w,blockIdx.x,threadIdx.x);
}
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

struct Schedule {
    Arena<Index> index;
    Arena<Uses> uses;
    explicit Schedule(Work w) : index(w.q.l.bodies), uses(w.q.l.nodes) {}
    void visitBody(Work,U) {} // wait until every body and adjustment is present
    void execute(Work work, bool all, bool missing) {
        Context w{work,index.ptr,uses.ptr};
        U bodies=w.q.l.bodies;
        uses.clear(w.q.l.nodes);
#ifdef __CUDACC__
        visit<<<bodies,Threads>>>(work);
        collect<<<bodies,Warp>>>(w);
        requests<<<1,Warp>>>(w,all,missing);
        select<<<(w.m.slots+127)/128,128>>>(w);
        sizeBodies<<<bodies,Threads>>>(work);
        linkObject<<<1,1>>>(work);
        encode<<<bodies,Lanes>>>(work);
#else
        for (U b=0; b<bodies; ++b) visit(work,b);
        for (U b=0; b<bodies; ++b) gather(w,b,0,1);
        Queue q;
        discover(w,q,0,1,all,missing);
        if (w.out->error) return;
        for (U pc=1; pc<w.m.slots; ++pc) w.selectPC(pc);
        for (U b=0; b<bodies; ++b) if (w.plan->live[b]) sizeBodies(work,b);
        layout(work);
        if (!w.out->error)
            for (U b=0; b<bodies; ++b) if (w.plan->live[b])
                for (U lane=0; lane<Lanes; ++lane) publish(work,b,lane);
#endif
    }
};
} // namespace parallel

int main(int argc, char **argv) { return native::run<parallel::Schedule>(argc,argv); }
