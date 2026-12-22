#pragma once
#include "select.cuh"
#include "../lexer-parallel/schedule.cuh"

namespace callbacks {
// Extend direct call/capture inventory with concrete function items
// passed to Result::map. Missing map targets must fail before layout.
MIR_HD inline void inventory(Context w, U b, U lane, U stride) {
    parallel::gather(w,b,lane,stride);
#ifdef __CUDA_ARCH__
    __syncwarp();
#endif
    auto &r=w.reach[b];
    auto &idx=w.index[b];
    U tail=idx.calls;
    for (U base=0; base<r.count; base+=stride) {
        U pc=base+lane<r.count ? r.pcs[base+lane] : 0;
        auto &x=w.m.code[pc];
        bool item=x.op==Call && x.crate==2 && x.def==Map && x.count==2;
        U slot=parallel::append(item,lane,tail);
        if (item && slot<parallel::MaxCalls) {
            Type fn=Shapes{{w.q}}.source(x.b);
            idx.local[slot]={fn.tag==12 && !fn.crate ? w.lookup(fn.def) : None,x.site};
        }
    }
    if (!lane) {
        idx.calls=tail;
        if (tail>parallel::MaxCalls) r.error=90;
    }
}

MIR_HD inline bool pinnedStd(Image q) {
    for (U i=0; i<q.p[1]; ++i) {
        auto c=q.p+11+i*5;
        if (c[0]==1) return c[1]==2229844877u && c[2]==2982481319u &&
            equal(q.text(c[3]),"std") &&
            equal(q.text(c[4]),"Svh { hash: Fingerprint(1704110110017382721, 11855289393826285885) }");
    }
    return false;
}

MIR_HD inline void discover(Context w, bool all, bool missing) {
    if (!w.pinnedCore() || !pinnedStd(w.q)) { w.fail(95); return; }
    // Append to an existing module plan without changing its entry ABI.
    U first=w.plan->requested;
    w.plan->missing=missing ? w.named("scan_escape") : None;
    const char *names[]={"unescape_char","unescape_byte","unescape_str","unescape_byte_str",
                         "unescape_raw_str","unescape_raw_byte_str","strip_shebang"};
    for (auto name : names) {
        U b=w.named(name);
        if (b==None) { w.fail(404); return; }
        w.request(b);
    }
    if (w.plan->requested==first) { w.fail(95); return; }
    if (!first) w.plan->root=w.plan->index[0];
    if (!Types{w.q}.entry(w.q.body(w.plan->index[first]))) { w.fail(95); return; }
    if (all) for (U b=0; b<w.q.l.bodies; ++b) w.request(b);
    for (U i=first; i<w.plan->requested; ++i) {
        U b=w.plan->index[i], def=w.q.body(b).def;
        auto &r=w.reach[b];
        if (r.error) { w.fail(r.error,r.site,def); return; }
        w.out->bodies[w.out->count++]=def;
        auto &index=w.index[b];
        for (U j=0; j<index.calls; ++j) {
            auto d=index.local[j];
            if (d.target==None || d.target==w.plan->missing) { w.fail(404,d.site,def); return; }
            w.request(d.target);
        }
    }
}
MIR_HD inline void selectPC(Context w, U pc) {
    if (!w.seen[pc]) return;
    U b=w.seen[pc]-1;
    if (!w.plan->live[b]) return;
    auto &frag=w.fragments[pc];
    Select{{w,b,frag}}.choose(pc);
    auto &x=w.m.code[pc];
    if (!frag.failure && adapter(w.q,x)) {
        // The encoder consumes exactly one ADR before branch relocation.
        // Validate its destination independently of the layout bounds check.
        U target=w.lookup(x.def);
        if (target==None || !frag.links || frag.edge[0].target!=w.m.slots+target ||
            frag.edge[0].offset>=frag.count || frag.words[frag.edge[0].offset]!=0x1000000a)
            frag.failure=90;
    }
}

// Resolve ADR before the ordinary branch relocations. All targets are in
// one aligned .text section bounded by TextBytes, hence in ADR range.
MIR_HD inline void emitBody(Work w, U b, U lane) {
    static_assert(TextBytes<1024*1024);
    auto &r=w.reach[b];
    for (U k=lane; k<r.count; k+=Lanes) {
        U pc=r.pcs[k];
        if (!adapter(w.q,w.m.code[pc])) continue;
        auto &frag=w.fragments[pc];
        Edge e=frag.edge[0];
        U delta=w.reach[e.target-w.m.slots].base-(r.base+frag.offset+e.offset);
        frag.words[e.offset]|=(delta&0x7ffff)<<5;
        frag.edge[0]=frag.edge[--frag.links];
    }
    publish(w,b,lane);
}
#ifdef __CUDACC__
__global__ void collect(Context w) { inventory(w,blockIdx.x,threadIdx.x,parallel::Warp); }
__global__ void dependencies(Context w, bool all, bool missing) { discover(w,all,missing); }
__global__ void select(Context w) {
    U pc=blockIdx.x*blockDim.x+threadIdx.x;
    if (pc<w.m.slots && !w.out->error) selectPC(w,pc);
}
__global__ void encode(Work w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) emitBody(w,blockIdx.x,threadIdx.x);
}
#endif

struct Schedule : parallel::Schedule {
    explicit Schedule(Work w) : parallel::Schedule(w) {}
    static size_t extraBytes(Layout l) {
        return l.bodies*sizeof(parallel::Index)+l.nodes*sizeof(parallel::Uses);
    }
    void execute(Work work, bool all, bool missing) {
        Context w{work,index.ptr,uses.ptr};
        U bodies=w.q.l.bodies;
        uses.clear(w.q.l.nodes);
#ifdef __CUDACC__
        parallel::visit<<<bodies,parallel::Threads>>>(work);
        callbacks::collect<<<bodies,parallel::Warp>>>(w);
        dependencies<<<1,1>>>(w,all,missing);
        callbacks::select<<<(w.m.slots+127)/128,128>>>(w);
        parallel::sizeBodies<<<bodies,parallel::Threads>>>(work);
        parallel::linkObject<<<1,1>>>(work);
        encode<<<bodies,Lanes>>>(work);
#else
        for (U b=0; b<bodies; ++b) parallel::visit(work,b);
        for (U b=0; b<bodies; ++b) inventory(w,b,0,1);
        discover(w,all,missing);
        if (w.out->error) return;
        for (U pc=1; pc<w.m.slots; ++pc) selectPC(w,pc);
        for (U b=0; b<bodies; ++b) if (w.plan->live[b]) parallel::sizeBodies(work,b);
        layout(work);
        if (!w.out->error)
            for (U b=0; b<bodies; ++b) if (w.plan->live[b])
                for (U lane=0; lane<Lanes; ++lane) emitBody(work,b,lane);
#endif
    }
};
} // namespace callbacks
