#pragma once

// Each block owns exactly one warp. Every prefix and failure vote includes
// inactive rows (zero contribution), even in the final partial tile.
namespace dataflow {
using namespace native;
constexpr U Warp=32, Full=~0u;
enum Fault : U { Clean, Swap, Missing, Duplicate, Cycle, Overflow, Late };
struct Workload { U parallel, serial; Tick serial_ns; };

__device__ inline U prefix(U units,U &cursor) {
    U sum=units;
    for (U d=1;d<Warp;d*=2) {
        U lower=__shfl_up_sync(Full,sum,d);
        if (threadIdx.x>=d) sum+=lower;
    }
    U base=cursor;
    cursor+=__shfl_sync(Full,sum,Warp-1);
    return base+sum-units;
}

__device__ inline bool publish(infer::Syntax q,U b,Workload &work) {
    auto f=q.body(b);
    if (f.root!=f.def || q.s->failure[b]) return false;
    U lane=threadIdx.x;
    U count=0;
    for (U i=lane;i<b;i+=Warp) count+=q.s->adjustments[i];
    U offset=__reduce_add_sync(Full,count);
    if (offset+q.s->adjustments[b]>q.l.adjustments) {
        if (!lane) q.s->failure[b]=(Tick(f.item)<<32)|90;
        return false;
    }
    auto o=ownerRange(q,b);
    bool active=false;
    for (U base=0;base<o.size;base+=Warp) {
        U i=o.base+base+lane;
        U n=base+lane<o.size ? q.info[i].firstAdjust : None;
        U at=prefix(n==None ? 0 : n,offset);
        if (n==None) continue;
        q.info[i].firstAdjust=at;
        for (U j=0;j<n;++j)
            q.table<Adjustment>(q.l.adj)[at+j]=q.pending[infer::SiteAdjustments*i+j];
        active=true;
    }
    work.parallel=q.s->adjustments[b];
    return active;
}
} // namespace dataflow
