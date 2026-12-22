// QIN5 to threaded typed MIR. Both schedulers run the same lowering functions.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <vector>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#endif
#include "compile.cuh"

#include "frame.hpp"

namespace lir {
static int run(int argc, char **argv) {
    check(argc==3 || argc==4,"worker input.qin out.bin [repeats]");
    int reps=argc==4 ? std::atoi(argv[3]) : 1;
    check(reps>0 && reps<=10000,"invalid repeat count");
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=44 && n<=16*1024*1024 && n%4==0,"invalid input size");
    Words input(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(input.data()),n)),"input read");
    auto start=Clock::now();
    Layout l=frame(input);
    U extent=std::max({l.fields,l.adjustments,l.bindings,l.patterns});
    Header h{Magic,l.bodies,l.nodes,begin(l.nodes+l.bodies)+l.adjustments};
    size_t bytes=sizeof(Header)+sizeof(Function)*l.bodies+sizeof(Instruction)*h.slots+sizeof(Interval)*l.bodies;
    std::vector<uint64_t> output(bytes/8);
    std::vector<double> samples;
#ifdef __CUDACC__
#define CUDA(call) do { auto status=(call); check(status==cudaSuccess,cudaGetErrorString(status)); } while (0)
    U *source;
    Info *info;
    void *buffer;
    CUDA(cudaMalloc(&source,n));
    CUDA(cudaMalloc(&info,l.nodes*sizeof(Info)));
    CUDA(cudaMalloc(&buffer,bytes));
    Module m=module(buffer,h);
    Image q{source,l};
#else
    std::vector<Info> info(l.nodes);
    Module m=module(output.data(),h);
    Image q{input.data(),l};
#endif
    double setup=elapsed(start);
    for (int repeat=0; repeat<reps; ++repeat) {
        start=Clock::now();
#ifdef __CUDACC__
        CUDA(cudaMemcpy(source,input.data(),n,cudaMemcpyHostToDevice));
        CUDA(cudaMemset(buffer,0,bytes));
        mirrorSites<<<(l.nodes+127)/128,128>>>(q,info);
        if (extent) resolvePlaces<<<(extent+127)/128,128>>>(q,info);
        lowerBodies<<<l.bodies,Lanes>>>(q,info,m,h);
        CUDA(cudaGetLastError());
        CUDA(cudaMemcpy(output.data(),buffer,bytes,cudaMemcpyDeviceToHost));
#else
        std::memset(output.data(),0,bytes);
        std::memcpy(output.data(),&h,sizeof(h));
        for (U i=0; i<l.nodes; ++i) info[i]=mirror(q,i);
        for (U i=0; i<extent; ++i) decorate(q,info.data(),i);
        for (U b=0; b<l.bodies; ++b) {
            auto owner=ownerRange(q,b);
            U active=0;
            Tick failure=~Tick(0);
            for (U lane=0; lane<Lanes; ++lane) {
                bool used=false;
                failure=std::min(failure,lowerLane(q,info.data(),m,b,owner,lane,used));
                active+=used;
            }
            terminals(q,m,b,active,failure);
        }
#endif
        samples.push_back(elapsed(start));
    }
#ifdef __CUDACC__
    CUDA(cudaFree(source)); CUDA(cudaFree(info)); CUDA(cudaFree(buffer));
#endif
    std::ofstream out(argv[2],std::ios::binary);
    out.write(reinterpret_cast<char*>(output.data()),bytes);
    out.close();
    check(bool(out),"output write");
    printf("{\"setup_us\":%.3f,\"upload_bytes\":%zu,\"output_bytes\":%zu,\"samples_us\":[",setup,size_t(n),bytes);
    for (int j=0; j<reps; ++j) printf("%s%.3f",j ? "," : "",samples[j]);
    puts("]}");
    return 0;
}
} // namespace lir
int main(int argc, char **argv) { return lir::run(argc,argv); }
