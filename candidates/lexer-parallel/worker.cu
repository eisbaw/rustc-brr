#include "index.cuh"
#include "layout.cuh"

namespace parallel {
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
__global__ void linkObject(Work w) { layout(w); }
__global__ void encode(Work w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) publish(w,blockIdx.x,threadIdx.x);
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
