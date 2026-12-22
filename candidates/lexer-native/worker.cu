#include "runner.cuh"

namespace native {
MIR_HD inline void selectLane(Work w, U b, U lane) {
    auto &r=w.reach[b];
    for (U j=lane; j<r.count; j+=Lanes) {
        U pc=r.pcs[j];
        Selector<>{w,b,w.fragments[pc]}.lower(pc);
    }
}
MIR_HD inline void graph(Work w, bool all, bool missing) {
    if (!w.pinnedCore()) { w.fail(95); return; }
    w.discover(all,missing);
    if (w.out->error) return;
    for (U j=0; j<w.plan->requested; ++j) {
        auto body=w.q.body(w.plan->index[j]);
        if (equal(w.q.text(body.kind),"Const")) {
            w.fail(95,body.item,body.def);
            return;
        }
    }
}

#ifdef __CUDACC__
__global__ void visit(Work w) {
    U b=blockIdx.x*blockDim.x+threadIdx.x;
    if (b<w.q.l.bodies) w.visit(b);
}
__global__ void requests(Work w, bool all, bool missing) { graph(w,all,missing); }
__global__ void select(Work w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) selectLane(w,blockIdx.x,threadIdx.x);
}
__global__ void sizeBodies(Work w) {
    U b=threadIdx.x;
    if (!w.out->error && b<w.q.l.bodies && w.plan->live[b]) layoutBody(w,b);
}
__global__ void linkObject(Work w) { layout(w); }
__global__ void encode(Work w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) publish(w,blockIdx.x,threadIdx.x);
}
#endif

struct Sequential {
    explicit Sequential(Work) {}
    void visitBody(Work w, U b) { w.visit(b); }
    void execute(Work w, bool all, bool missing) {
#ifdef __CUDACC__
        U bodies=w.q.l.bodies;
        visit<<<(bodies+31)/32,32>>>(w);
        requests<<<1,1>>>(w,all,missing);
        select<<<bodies,Lanes>>>(w);
        sizeBodies<<<1,MaxBodies>>>(w);
        linkObject<<<1,1>>>(w);
        encode<<<bodies,Lanes>>>(w);
#else
        graph(w,all,missing);
        if (!w.out->error) {
            for (U b=0; b<w.q.l.bodies; ++b) if (w.plan->live[b]) {
                for (U lane=0; lane<Lanes; ++lane) selectLane(w,b,lane);
                layoutBody(w,b);
            }
            layout(w);
            if (!w.out->error)
                for (U b=0; b<w.q.l.bodies; ++b) if (w.plan->live[b])
                    for (U lane=0; lane<Lanes; ++lane) publish(w,b,lane);
        }
#endif
    }
};
} // namespace native
int main(int argc, char **argv) { return native::run<native::Sequential>(argc,argv); }
