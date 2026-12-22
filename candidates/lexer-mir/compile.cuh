#pragma once
#include "lower.cuh"

namespace lir {

MIR_HD inline Module module(void *data, const Header &h) {
    auto fn=reinterpret_cast<Function*>(static_cast<Header*>(data)+1);
    auto code=reinterpret_cast<Instruction*>(fn+h.bodies);
    return {fn,code,reinterpret_cast<Interval*>(code+h.slots),h.nodes,h.slots};
}
MIR_HD inline Owner ownerRange(Image q, U b) {
    U id=q.body(b).root;
    for (U j=0; j<q.l.owners; ++j)
        if (q.owner(j).def==id) return q.owner(j);
    return {};
}

MIR_HD inline void terminals(Image q, Module m, U b, U lanes, Tick failure) {
    auto f=q.body(b);
    U entry=begin(f.params ? paramSite(q,f,0) : f.value);
    U err=failure==~Tick(0) ? 0 : U(failure);
    U site=err ? U(failure>>32) : f.value;
    if (!lanes && !err) err=35;
    m.fn[b]={f.def,f.root,entry,m.ret(b),m.resume(b),err,site,lanes};
    auto &ret=m.code[m.ret(b)];
    ret.op=Return; ret.body=f.def; ret.site=f.value; ret.a=f.value;
    auto &cleanup=m.code[m.resume(b)];
    cleanup.op=Resume; cleanup.body=f.def; cleanup.site=f.value;
    auto &trap=m.code[m.trap(b)];
    trap.op=Unreachable; trap.body=f.def; trap.site=f.value;
}

MIR_HD inline Tick lowerLane(Image q, const Info *d, Module m, U b, Owner owner, U lane, bool &used) {
    for (U j=lane; j<owner.size; j+=Lanes) {
        U i=owner.base+j;
        if (d[i].form==Skip || d[i].body!=q.body(b).def) continue;
        used=true;
        Lower lower(q,d,m,b,i);
        lower.lower();
        if (lower.error) return (Tick(i)<<32)|lower.error;
    }
    return ~Tick(0);
}

#ifdef __CUDACC__
__global__ void mirrorSites(Image q, Info *d) {
    U i=blockDim.x*blockIdx.x+threadIdx.x;
    if (i<q.l.nodes) d[i]=mirror(q,i);
}
__global__ void resolvePlaces(Image q, Info *d) {
    decorate(q,d,blockDim.x*blockIdx.x+threadIdx.x);
}
__device__ inline Tick now() {
    Tick v;
    asm volatile("mov.u64 %0, %%globaltimer;" : "=l"(v));
    return v;
}
__device__ inline U lowerBody(U b, Image q, const Info *d, Module m, Header h, const Tick *refused) {
    __shared__ Tick failure;
    __shared__ Owner owner;
    if (!threadIdx.x) {
        m.times[b].start=now();
        failure=~Tick(0);
        owner=ownerRange(q,b);
        if (!b) *(reinterpret_cast<Header*>(m.fn)-1)=h;
    }
    __syncthreads();
    bool used=false;
    Tick err=refused && refused[b] ? refused[b] : lowerLane(q,d,m,b,owner,threadIdx.x,used);
    if (err!=~Tick(0)) atomicMin(&failure,err);
    U lanes=__syncthreads_count(used);
    if (!threadIdx.x) {
        terminals(q,m,b,lanes,failure);
        m.times[b].end=now();
    }
    return lanes;
}
__global__ void lowerBodies(Image q, const Info *d, Module m, Header h, const Tick *refused=nullptr) {
    lowerBody(blockIdx.x,q,d,m,h,refused);
}
#endif
} // namespace lir
