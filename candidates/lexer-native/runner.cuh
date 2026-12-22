#pragma once
#ifdef __CUDACC__
#include <cuda_runtime.h>
#endif
#include <algorithm>
#include <cstring>
#include <fstream>
#include "../lexer-mir/frame.hpp"
#include "object.cuh"

namespace native {
#ifdef GPU_CHECK_PUBLICATION_BATCH
#include "../lexer-warp-publish/batch.cuh"
#endif
#ifdef __CUDACC__
#ifdef GPU_LEXER_COHORT
// A CUDA failure can poison all in-flight jobs on the shared context.
#define CUDA(call) do { auto status=(call); if (status!=cudaSuccess) { \
    fprintf(stderr,"lexer cohort CUDA %s: %s\n", #call, cudaGetErrorString(status)); _Exit(1); } } while (0)
#else
#define CUDA(call) do { auto status=(call); check(status==cudaSuccess,cudaGetErrorString(status)); } while (0)
#endif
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

template<class Schedule, bool ReportBytes=false> int runWithReport(int argc, char **argv, FILE *report) {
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
    Schedule schedule(w);
#ifdef GPU_CHECK_PUBLICATION_BATCH
    PublicationBatch batch;
#endif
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
        schedule.execute(w,all,missing);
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
            schedule.visitBody(w,b);
        }
        schedule.execute(w,all,missing);
        output=*result.ptr;
#endif
#if defined(GPU_GRAPH_XID) && !defined(GPU_LIBRARY_ONLY)
        if (!output.error && output.size && output.size<=TextBytes)
            retainGraphLexer(result.ptr->object,output.object,output.size);
#endif
        samples.push_back(elapsed(start));
#ifdef GPU_CHECK_PUBLICATION_BATCH
        if (reps>1) batch.observe(output);
#endif
    }
    if (!output.error) {
        check(output.size && output.size<=TextBytes,"empty output");
        std::ofstream out(argv[2],std::ios::binary);
        out.write(reinterpret_cast<char*>(output.object),output.size);
        out.close();
        check(bool(out),"output write");
    }
    fputc('{',report);
#ifdef GPU_CHECK_PUBLICATION_BATCH
    fprintf(report,"\"verified_repeats\":%u,",batch.verified);
#endif
    if constexpr (ReportBytes) {
        // Sum the actual live allocation payloads including the input
        // image. Exclude driver bookkeeping, stack and host staging.
        size_t total=size_t(n)+bytes+sizeof(Info)*l.nodes+sizeof(Reach)*l.bodies+
            (sizeof(U)+sizeof(Fragment))*h.slots+sizeof(Plan)+sizeof(Output)+Schedule::extraBytes(l);
        fprintf(report,"\"arena_bytes\":%zu,",total);
    }
    fprintf(report,"\"setup_us\":%.3f,\"upload_bytes\":%zu,\"output_bytes\":%u,\"terminal_bytes\":%zu,"
           "\"error\":%u,\"at\":%u,\"owner\":%u,\"words\":%u,\"bodies\":[",
           setup,size_t(n),output.size,sizeof(output),output.error,output.at,output.owner,output.words);
    for (U j=0; j<output.count; ++j) fprintf(report,"%s%u",j ? "," : "",output.bodies[j]);
    fprintf(report,"],\"samples_us\":[");
    for (int j=0; j<reps; ++j) fprintf(report,"%s%.3f",j ? "," : "",samples[j]);
    fputs("]}\n",report);
    return output.error ? 1 : 0;
}

template<class Schedule, bool ReportBytes=false> int run(int argc, char **argv) {
    return runWithReport<Schedule,ReportBytes>(argc,argv,stdout);
}
} // namespace native
