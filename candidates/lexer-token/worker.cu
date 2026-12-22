#include "object.cuh"
#include "../lexer-parallel/layout.cuh"

namespace token {
MIR_HD inline void selectInstruction(Context w, U pc) {
    if (w.seen[pc]) {
        U b=w.seen[pc]-1;
        if (w.plan->live[b]) Select{{w,b,w.fragments[pc]}}.lowerToken(pc);
    }
}

#ifdef __CUDACC__
__global__ void collect(Context w) {
    parallel::gather(w,blockIdx.x,threadIdx.x,parallel::Warp);
}
__global__ void requests(Context w, bool all, bool missing) { w.discover(all,missing); }
__global__ void select(Context w) {
    U pc=blockIdx.x*blockDim.x+threadIdx.x;
    if (pc<w.m.slots && !w.out->error) selectInstruction(w,pc);
}
__global__ void linkObject(Context w) { link(w); }
__global__ void encode(Context w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) encodeBody(w,blockIdx.x,threadIdx.x);
}
#endif

struct Schedule {
    Arena<parallel::Index> index;
    Arena<parallel::Uses> uses;
    Arena<Metadata> meta;
    explicit Schedule(Work w) : index(w.q.l.bodies), uses(w.q.l.nodes) {}
    void visitBody(Work,U) {} // Pack after all adjustments are present.
    void execute(Work work, bool all, bool missing) {
        Context w{{work,index.ptr,uses.ptr},meta.ptr};
        U bodies=w.q.l.bodies;
        uses.clear(w.q.l.nodes);
        meta.clear();
#ifdef __CUDACC__
        parallel::visit<<<bodies,parallel::Threads>>>(work);
        collect<<<bodies,parallel::Warp>>>(w);
        requests<<<1,1>>>(w,all,missing);
        select<<<(w.m.slots+127)/128,128>>>(w);
        parallel::sizeBodies<<<bodies,parallel::Threads>>>(work);
        linkObject<<<1,1>>>(w);
        encode<<<bodies,Lanes>>>(w);
#else
        for (U b=0; b<bodies; ++b) parallel::visit(work,b);
        for (U b=0; b<bodies; ++b) parallel::gather(w,b,0,1);
        w.discover(all,missing);
        if (w.out->error) return;
        for (U pc=1; pc<w.m.slots; ++pc) selectInstruction(w,pc);
        for (U b=0; b<bodies; ++b) if (w.plan->live[b]) parallel::sizeBodies(work,b);
        link(w);
        if (!w.out->error)
            for (U b=0; b<bodies; ++b) if (w.plan->live[b])
                for (U lane=0; lane<Lanes; ++lane) encodeBody(w,b,lane);
#endif
    }
};
} // namespace token
int main(int argc, char **argv) { return native::run<token::Schedule>(argc,argv); }
