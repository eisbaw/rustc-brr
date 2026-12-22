#pragma once
#include "../lexer-native/runner.cuh"

namespace parallel {
using namespace native;

// For this projection a body's dense HIR interval, three exit PCs and
// the adjustment range fit into a single directly indexed shared table.
// Encoded successors are 1-based. Zero means no edge.
constexpr U Invalid=0x7fff, Visited=0x80000000u;
struct Packed {
    U edges[MaxPCs];
    uint16_t queue[MaxPCs];
};
struct Range {
    U first, sites, exits, adjust, count;
    MIR_HD U local(U pc) const {
        if (!pc) return 0;
        if (pc-first<sites) return pc-first+1;
        if (pc-exits<3) return pc-exits+sites+1;
        if (pc>=adjust && pc-adjust<count-sites-3) return pc-adjust+sites+4;
        return Invalid;
    }
    MIR_HD U global(U i) const {
        if (i<=sites) return first+i-1;
        if (i<=sites+3) return exits+i-sites-1;
        return adjust+i-sites-4;
    }
    MIR_HD U successors(const Instruction &x, U owner) const {
        if (!x.op || x.body!=owner || (x.other && x.unwind)) return Invalid;
        return local(x.next) | (local(x.other ? x.other : x.unwind)<<16);
    }
};
#ifdef __CUDACC__
constexpr U Warp=32, Full=0xffffffff;
__device__ inline U preceding(U mask, U lane) {
    return __popc(mask & ((1u<<lane)-1));
}
#endif

// Consume at most 16 queue entries per step. Rank the children by
// (parent position, successor slot), dropping duplicates in that order.
// This preserves exactly the serial breadth-first instruction order.
MIR_HD inline U traverse(Packed &p, U start, U lane) {
    if (!start || start==Invalid) return 0;
    if (!lane) {
        p.queue[0]=start;
        p.edges[start]|=Visited;
    }
    U tail=1;
#ifdef __CUDA_ARCH__
    __syncwarp();
    for (U head=0; head<tail;) {
        U slot=head+lane/2;
        U row=slot<tail ? p.edges[p.queue[slot]] : 0;
        U child=(row>>((lane&1)*16)) & Invalid;
        if (__any_sync(Full,child==Invalid)) return 0;
        U peers=__match_any_sync(Full,child);
        bool add=child && !preceding(peers,lane) && !(p.edges[child]&Visited);
        U additions=__ballot_sync(Full,add);
        head+=min(tail-head,16u);
        if (add) {
            p.edges[child]|=Visited;
            p.queue[tail+preceding(additions,lane)]=child;
        }
        tail+=__popc(additions);
        __syncwarp();
    }
#else
    for (U head=0; head<tail; ++head) {
        U row=p.edges[p.queue[head]];
        for (U shift=0; shift<=16; shift+=16) {
            U child=(row>>shift)&Invalid;
            if (child==Invalid) return 0;
            if (child && !(p.edges[child]&Visited)) {
                p.edges[child]|=Visited;
                p.queue[tail++]=child;
            }
        }
    }
#endif
    return tail;
}

struct Visit {
    Range range;
    U error, frame, count;
    MIR_HD void start(Work w, U b) {
        Owner o=ownerRange(w.q,b);
        range={begin(o.base),3*o.size,w.m.ret(b),begin(w.q.l.nodes+w.q.l.bodies),
               3*o.size+3+w.q.l.adjustments};
        error=w.m.fn[b].error;
        frame=32+16*o.size;
        if (frame>32752) error=91;
        if (range.count>=MaxPCs) error=90;
        count=0;
    }
    MIR_HD void pack(Work w, U b, Packed &p, U lane, U stride) const {
        if (!error) for (U i=1+lane; i<=range.count; i+=stride)
            p.edges[i]=range.successors(w.m.code[range.global(i)],w.q.body(b).def);
    }
    MIR_HD void finish(Work w, U b, const Packed &p, U lane, U stride) const {
        Reach &r=w.reach[b];
        if (!lane) {
            r.error=error ? error : count ? 0 : 90;
            r.site=w.m.fn[b].at;
            r.frame=frame;
            r.count=count;
        }
        for (U k=lane; k<count; k+=stride) {
            U pc=range.global(p.queue[k]);
            r.pcs[k]=pc;
            w.seen[pc]=b+1;
        }
    }
};
#ifdef __CUDACC__
__device__ inline void visitBody(Work w, U b) {
    __shared__ Packed p;
    __shared__ Visit v;
    U lane=threadIdx.x;
    if (!lane) v.start(w,b);
    __syncthreads();
    v.pack(w,b,p,lane,blockDim.x);
    __syncthreads();
    if (lane<Warp && !v.error) {
        U n=traverse(p,v.range.local(w.m.fn[b].entry),lane);
        if (!lane) v.count=n;
    }
    __syncthreads();
    v.finish(w,b,p,lane,blockDim.x);
}
__global__ void visit(Work w) { visitBody(w,blockIdx.x); }
#else
inline void visit(Work w, U b) {
    Visit v;
    Packed p;
    v.start(w,b);
    v.pack(w,b,p,0,1);
    if (!v.error) v.count=traverse(p,v.range.local(w.m.fn[b].entry),0);
    v.finish(w,b,p,0,1);
}
#endif
} // namespace parallel
