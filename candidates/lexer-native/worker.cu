#ifdef __CUDACC__
#include <cuda_runtime.h>
#endif
#include <algorithm>
#include <cstring>
#include <fstream>
#include "../lexer-mir/frame.hpp"
#include "object.cuh"

namespace native {
MIR_HD inline void selectLane(Work w, U b, U lane) {
    auto &r=w.reach[b];
    for (U j=lane; j<r.count; j+=Lanes) {
        U pc=r.pcs[j];
        Selector{w,b,w.fragments[pc]}.lower(pc);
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
#define CUDA(call) do { auto status=(call); check(status==cudaSuccess,cudaGetErrorString(status)); } while (0)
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

template<class T> struct Arena {
    T *ptr;
    explicit Arena(size_t count=1) {
#ifdef __CUDACC__
        CUDA(cudaMalloc(&ptr,sizeof(T)*count));
#else
        ptr=new T[count];
#endif
    }
    void clear(size_t count=1) {
#ifdef __CUDACC__
        CUDA(cudaMemset(ptr,0,sizeof(T)*count));
#else
        std::memset(ptr,0,sizeof(T)*count);
#endif
    }
    ~Arena() {
#ifdef __CUDACC__
        CUDA(cudaFree(ptr));
#else
        delete[] ptr;
#endif
    }
};

static int run(int argc, char **argv) {
    check(argc>=3 && argc<=5,"worker input.qin output.o [repeats] [--all|--missing]");
    bool all=!strcmp(argv[argc-1],"--all"), missing=!strcmp(argv[argc-1],"--missing");
    int nargs=argc-(all || missing);
    int reps=nargs==4 ? std::atoi(argv[3]) : 1;
    check((nargs==3 || nargs==4) && reps>0 && reps<=10000,"invalid repeat count");
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=44 && n<=16*1024*1024 && n%4==0,"invalid input size");
    Words input(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(input.data()),n)),"input read");
    check(!std::ifstream(argv[2]).good(),"output already exists");
    auto start=Clock::now();
    Layout l=frame(input);
    check(l.bodies<=MaxBodies,"too many body owners");
    U extent=std::max({l.fields,l.adjustments,l.bindings,l.patterns});
    Header h{Magic,l.bodies,l.nodes,begin(l.nodes+l.bodies)+l.adjustments};
    size_t bytes=sizeof(Header)+sizeof(Function)*l.bodies+sizeof(Instruction)*h.slots+sizeof(Interval)*l.bodies;
    Arena<uint64_t> lir(bytes/8);
    Arena<Info> info(l.nodes);
    Arena<Reach> reach(l.bodies);
    Arena<U> seen(h.slots);
    Arena<Fragment> fragments(h.slots);
    Arena<Plan> plan;
    Arena<Output> result;
    Output output{};
#ifdef __CUDACC__
    Arena<U> upload(input.size());
    Image q{upload.ptr,l};
#else
    Image q{input.data(),l};
#endif
    auto m=module(lir.ptr,h);
    Work w{q,m,reach.ptr,seen.ptr,fragments.ptr,plan.ptr,result.ptr};
    std::vector<double> samples;
    double setup=elapsed(start);
    for (int repeat=0; repeat<reps; ++repeat) {
        start=Clock::now();
#ifdef __CUDACC__
        CUDA(cudaMemcpy(upload.ptr,input.data(),n,cudaMemcpyHostToDevice));
#endif
        lir.clear(bytes/8); seen.clear(h.slots); plan.clear(); result.clear();
#ifdef __CUDACC__
        mirrorSites<<<(l.nodes+127)/128,128>>>(q,info.ptr);
        if (extent) resolvePlaces<<<(extent+127)/128,128>>>(q,info.ptr);
        lowerBodies<<<l.bodies,Lanes>>>(q,info.ptr,m,h);
        visit<<<(l.bodies+31)/32,32>>>(w);
        requests<<<1,1>>>(w,all,missing);
        select<<<l.bodies,Lanes>>>(w);
        sizeBodies<<<1,MaxBodies>>>(w);
        linkObject<<<1,1>>>(w);
        encode<<<l.bodies,Lanes>>>(w);
        CUDA(cudaGetLastError());
        CUDA(cudaMemcpy(&output,result.ptr,sizeof(output),cudaMemcpyDeviceToHost));
#else
        for (U i=0; i<l.nodes; ++i) info.ptr[i]=mirror(q,i);
        for (U i=0; i<extent; ++i) decorate(q,info.ptr,i);
        for (U b=0; b<l.bodies; ++b) {
            auto owner=ownerRange(q,b);
            U active=0;
            Tick failure=~Tick(0);
            for (U lane=0; lane<Lanes; ++lane) {
                bool used=false;
                failure=std::min(failure,lowerLane(q,info.ptr,m,b,owner,lane,used));
                active+=used;
            }
            terminals(q,m,b,active,failure);
            w.visit(b);
        }
        graph(w,all,missing);
        if (!w.out->error) {
            for (U b=0; b<l.bodies; ++b) if (plan.ptr->live[b]) {
                for (U lane=0; lane<Lanes; ++lane) selectLane(w,b,lane);
                layoutBody(w,b);
            }
            layout(w);
            if (!w.out->error)
                for (U b=0; b<l.bodies; ++b) if (plan.ptr->live[b])
                    for (U lane=0; lane<Lanes; ++lane) publish(w,b,lane);
        }
        output=*result.ptr;
#endif
        samples.push_back(elapsed(start));
    }
    if (!output.error) {
        check(output.size && output.size<=TextBytes,"empty output");
        std::ofstream out(argv[2],std::ios::binary);
        out.write(reinterpret_cast<char*>(output.object),output.size);
        out.close();
        check(bool(out),"output write");
    }
    printf("{\"setup_us\":%.3f,\"upload_bytes\":%zu,\"output_bytes\":%u,\"terminal_bytes\":%zu,"
           "\"error\":%u,\"at\":%u,\"owner\":%u,\"words\":%u,\"bodies\":[",
           setup,size_t(n),output.size,sizeof(output),output.error,output.at,output.owner,output.words);
    for (U j=0; j<output.count; ++j) printf("%s%u",j ? "," : "",output.bodies[j]);
    printf("],\"samples_us\":[");
    for (int j=0; j<reps; ++j) printf("%s%.3f",j ? "," : "",samples[j]);
    puts("]}");
    return output.error ? 1 : 0;
}
} // namespace native
int main(int argc, char **argv) { return native::run(argc,argv); }
