// Diagnostic replay of unsolved rustc MIR outlives and liveness constraints.
// Never linked into the native compiler.
#include "../lexer-native/runner.cuh"
using namespace native;

#ifdef __CUDACC__
// A block solves one 32-point slice. Every edge a:b adds b's points to a.
__global__ void propagate(const U *data,U *sets) {
    auto owner=data+1+5*blockIdx.x;
    U regions=owner[0], width=owner[1], n=owner[2], offset=owner[3];
    if (blockIdx.y>=width) return;
    auto edges=data+owner[4];
    auto live=sets+offset+blockIdx.y*regions;
    bool changed;
    do {
        changed=false;
        for (U j=threadIdx.x;j<n;j+=blockDim.x) {
            U src=atomicOr(live+edges[2*j+1],0u);
            U prior=atomicOr(live+edges[2*j],src);
            changed|=(src&~prior)!=0;
        }
    } while (__syncthreads_or(changed));
}
#endif

int main(int argc,char **argv) {
    check(argc==3,"regions seeds solved");
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=4 && n%4==0 && n<=64*1024*1024,"region input size");
    Words data(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(data.data()),n)),"region input");
    U bodies=data[0], end=1+5*bodies, total=0,width=0;
    check(bodies && bodies<=MaxBodies && end<=data.size(),"region header");
    for (U b=0;b<bodies;++b) {
        auto p=data.data()+1+5*b;
        check(p[0] && p[0]<=65536 && p[1] && p[1]<=1024 && p[2]<=data.size()/2 &&
            p[3]==total && p[4]==end && end+2*p[2]<=data.size(),"region row");
        for (U j=0;j<2*p[2];++j) check(data[end+j]<p[0],"region edge");
        end+=2*p[2];
        width=std::max(width,p[1]);
        check(total+p[0]*p[1]<=data.size(),"region capacity");
        total+=p[0]*p[1];
    }
    check(end+total==data.size(),"region seeds");
    U *live=data.data()+end;
#ifdef __CUDACC__
    Arena<U> input(data.size());
    CUDA(cudaMemcpy(input.ptr,data.data(),n,cudaMemcpyHostToDevice));
    propagate<<<dim3(bodies,width),128>>>(input.ptr,input.ptr+end);
    CUDA(cudaGetLastError());
    CUDA(cudaMemcpy(live,input.ptr+end,total*4,cudaMemcpyDeviceToHost));
#else
    for (U b=0;b<bodies;++b) {
        auto p=data.data()+1+5*b;
        for (U col=0;col<p[1];++col) {
            U *slice=live+p[3]+col*p[0];
            bool changed;
            do {
                changed=false;
                for (U j=0;j<p[2];++j) {
                    auto edge=data.data()+p[4]+2*j;
                    U before=slice[edge[0]];
                    slice[edge[0]]|=slice[edge[1]];
                    changed|=before!=slice[edge[0]];
                }
            } while (changed);
        }
    }
#endif
    std::ofstream out(argv[2],std::ios::binary);
    out.write(reinterpret_cast<char*>(live),total*4);
    out.close();
    check(bool(out),"write region solution");
}
