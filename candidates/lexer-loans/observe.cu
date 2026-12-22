// Untimed typed replay of the actual module pass. Returns masks indexed by
// native PC and the origin PCs that give each bit meaning. No stock inputs.
#include "../lexer-module/analysis.cuh"
#include "../lexer-parallel/layout.cuh"

namespace observe {
using namespace module_checks;
MIR_HD void append(Work w,U def,U event,U a,U b,U c,U d) {
    auto out=w.out;
#ifdef __CUDA_ARCH__
    U offset=atomicAdd(&out->size,24);
#else
    U offset=out->size;
    out->size+=24;
#endif
    if (offset+24>TextBytes) return; // runner rejects oversize output
    U data[]={def,event,a,b,c,d};
    for (U j=0;j<6;++j) reinterpret_cast<U*>(out->object+offset)[j]=data[j];
}
MIR_HD void inspect(Work w,U b,Loans &scratch,U lane,U stride) {
    U def=w.q.body(b).def;
    auto &r=w.reach[b];
    auto &s=scratch.stored;
    if (!lane) s.count=0;
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    checkStored(w,b,s,lane,stride);
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (!lane) append(w,def,0,r.count,s.count,r.error,r.site);
    if (s.count && s.count<=32) {
        for (U i=lane;i<s.count;i+=stride) {
            U pc=s.origin[i];
            append(w,def,1,i,pc,w.m.code[pc].site,Operand);
        }
        for (U i=lane;i<r.count;i+=stride) {
            U pc=r.pcs[i], row=s.range.local(pc);
            U active=s.issued[row]&s.live[row];
            if (active) append(w,def,2,pc,active,0,0);
        }
    }
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    // Also collect temporaries after rejected stored loans for comparison
    // only. Production stops on the first diagnostic for each body.
    auto &t=scratch.temps;
    checkTemps(w,b,t,lane,stride);
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (!lane) append(w,def,3,r.count,t.count,r.error,r.site);
    if (!t.count || t.count>t.Limit) return;
    for (U i=lane;i<t.count;i+=stride) {
        auto &x=t.loan[i];
        append(w,def,4,i,x.origin,x.span,x.cause);
    }
    for (U i=lane;i<r.count;i+=stride) {
        U pc=r.pcs[i], row=t.range.local(pc);
        U lo=t.active[row][0], hi=t.active[row][1];
        if (lo || hi) append(w,def,5,pc,lo,hi,0);
    }
}
#ifdef __CUDACC__
__global__ void capture(Work w) {
    __shared__ Loans state;
    inspect(w,blockIdx.x,state,threadIdx.x,blockDim.x);
}
#endif
struct Schedule {
    explicit Schedule(Work) {}
#ifndef __CUDACC__
    void visitBody(Work w,U b) { parallel::visit(w,b); }
#endif
    void execute(Work w,bool,bool) {
#ifdef __CUDACC__
        parallel::visit<<<w.q.l.bodies,parallel::Threads>>>(w);
        capture<<<w.q.l.bodies,64>>>(w);
#else
        Loans state;
        for (U b=0;b<w.q.l.bodies;++b) inspect(w,b,state,0,1);
#endif
    }
};
}
int main(int argc,char **argv) {
    return native::run<observe::Schedule>(argc,argv);
}
