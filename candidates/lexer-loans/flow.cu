// Diagnostic MIR replay. The native object workers cannot see this packet.
#include "../lexer-native/runner.cuh"
using namespace native;

namespace flow {
constexpr U HeaderWords=7, Fields=6;
struct Body {
    U regions, points, loans, arcs, edges, start, output;
    MIR_HD U columns() const { return (points+31)/32; }
    MIR_HD U size() const { return 2*arcs+2*edges+loans+Fields*points+regions*columns(); }
};
MIR_HD Body body(const U *p,U b) {
    auto r=p+1+HeaderWords*b;
    return {r[0],r[1],r[2],r[3],r[4],r[5],r[6]};
}
struct View {
    U *subset, *cfg, *region, *effect, *live;
    MIR_HD View(U *p,Body b) : subset(p+b.start),cfg(subset+2*b.arcs),region(cfg+2*b.edges),
        effect(region+b.loans),live(effect+Fields*b.points) {}
};

MIR_HD U load(U *p) {
#ifdef __CUDA_ARCH__
    return atomicOr(p,0u);
#else
    return *p;
#endif
}
MIR_HD bool extend(U *p,U mask) {
#ifdef __CUDA_ARCH__
    U prev=atomicOr(p,mask);
#else
    U prev=*p;
    *p|=mask;
#endif
    return (mask&~prev)!=0;
}
MIR_HD bool any(bool more) {
#ifdef __CUDA_ARCH__
    return __syncthreads_or(more);
#else
    return more;
#endif
}

// Solve one column of 32 location memberships for every region.
MIR_HD void regions(Body b,View v,U col,U lane,U stride) {
    if (col>=b.columns()) return;
    auto row=v.live+col*b.regions;
    bool more;
    do {
        more=false;
        for (U j=lane;j<b.arcs;j+=stride)
            more|=extend(row+v.subset[2*j],load(row+v.subset[2*j+1]));
    } while (any(more));
}

// Follow rustc_borrowck::dataflow::Borrows. A point has a state on entry,
// an early scope kill before invalidation checks, and a primary transfer
// generating a loan and killing overwritten places. Only exits flow onward.
MIR_HD void solve(Body b,View v,U *out,bool skipEnd,U lane,U stride) {
    U *rows=out+Fields*b.output;
    bool more;
    do {
        more=false;
        for (U p=lane;p<b.points;p+=stride) {
            U *dst=rows+p*Fields;
            auto effect=v.effect+p*Fields;
            for (U group=0;group<2;++group) {
                U keep=0;
                for (U i=32*group;i<b.loans && i<32*group+32;++i) {
                    U r=v.region[i];
                    if (v.live[(p/32)*b.regions+r]&(1u<<(p%32))) keep|=1u<<(i%32);
                }
                U before=load(dst+group);
                U active=skipEnd ? before : before&keep;
                U next=(active|effect[group])&~effect[group+2];
                more|=extend(dst+2+group,next);
                dst[4+group]=active&effect[group+4];
            }
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
        for (U j=lane;j<b.edges;j+=stride) {
            U *src=rows+Fields*v.cfg[2*j]+2;
            U *dst=rows+Fields*v.cfg[2*j+1];
            for (U k=0;k<2;++k) more|=extend(dst+k,load(src+k));
        }
    } while (any(more));
}

#ifdef __CUDACC__
__global__ void closeRegions(U *p) {
    auto b=body(p,blockIdx.x);
    regions(b,View(p,b),blockIdx.y,threadIdx.x,blockDim.x);
}
__global__ void activeLoans(U *p,U *out,bool skipEnd) {
    auto b=body(p,blockIdx.x);
    solve(b,View(p,b),out,skipEnd,threadIdx.x,blockDim.x);
}
#endif
} // namespace flow

int main(int argc,char **argv) {
    using namespace flow;
    bool omit=argc==4 && !strcmp(argv[3],"--omit-scope-kills");
    check(argc==3 || omit,"flow unsolved.bin result.bin [--omit-scope-kills]");
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=4 && n%4==0 && n<=64*1024*1024,"packet size");
    Words data(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(data.data()),n)),"read");
    U count=data[0],start=1+HeaderWords*count,points=0,cols=0;
    check(count && count<=MaxBodies && start<=data.size(),"header");
    for (U i=0;i<count;++i) {
        auto b=body(data.data(),i);
        check(b.regions && b.regions<=4096 && b.points && b.points<=32768 && b.loans<=64 &&
            b.arcs<=data.size()/2 && b.edges<=data.size()/2 && b.start==start &&
            b.output==points && start+b.size()<=data.size(),"body");
        View v(data.data(),b);
        for (U j=0;j<2*b.arcs;++j) check(v.subset[j]<b.regions,"subset");
        for (U j=0;j<2*b.edges;++j) check(v.cfg[j]<b.points,"cfg");
        for (U j=0;j<b.loans;++j) check(v.region[j]<b.regions,"loan");
        start+=b.size();
        points+=b.points;
        cols=std::max(cols,b.columns());
    }
    check(start==data.size(),"trailing data");
    Words result(points*Fields);
    Arena<U> input(data.size()), output(result.size());
    auto begin=Clock::now();
#ifdef __CUDACC__
    CUDA(cudaMemcpy(input.ptr,data.data(),n,cudaMemcpyHostToDevice));
    output.clear(result.size());
    closeRegions<<<dim3(count,cols),128>>>(input.ptr);
    activeLoans<<<count,128>>>(input.ptr,output.ptr,omit);
    CUDA(cudaGetLastError());
    CUDA(cudaMemcpy(result.data(),output.ptr,result.size()*4,cudaMemcpyDeviceToHost));
#else
    for (U i=0;i<count;++i) {
        auto b=body(data.data(),i);
        View v(data.data(),b);
        for (U j=0;j<b.columns();++j) regions(b,v,j,0,1);
        solve(b,v,result.data(),omit,0,1);
    }
#endif
    printf("{\"us\":%.3f,\"bodies\":%u,\"points\":%u}\n",elapsed(begin),count,points);
    std::ofstream out(argv[2],std::ios::binary);
    out.write(reinterpret_cast<char*>(result.data()),result.size()*4);
    out.close();
    check(bool(out),"write");
}
