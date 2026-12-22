#include "inspect.cuh"
#include <memory>
#include <string>
#include <type_traits>

namespace places {
struct Typed {
    Arena<Info> info;
    Schedule native;
    explicit Typed(Work w): info(w.q.l.nodes), native(w) {}
    void execute(Work w, Header h, bool all, bool missing) {
        auto q=w.q;
        auto l=q.l;
        U extent=std::max({l.fields,l.adjustments,l.bindings,l.patterns});
#ifdef __CUDACC__
        mirrorSites<<<(l.nodes+127)/128,128>>>(q,info.ptr);
        if (extent) resolvePlaces<<<(extent+127)/128,128>>>(q,info.ptr);
        lowerBodies<<<l.bodies,Lanes>>>(q,info.ptr,w.m,h);
#else
        for (U i=0;i<l.nodes;++i) info.ptr[i]=mirror(q,i);
        for (U i=0;i<extent;++i) decorate(q,info.ptr,i);
        for (U b=0;b<h.bodies;++b) {
            U active=0;
            Tick failure=~Tick(0);
            auto owner=ownerRange(q,b);
            for (U lane=0;lane<Lanes;++lane) {
                bool used=false;
                failure=std::min(failure,lowerLane(q,info.ptr,w.m,b,owner,lane,used));
                active+=used;
            }
            terminals(q,w.m,b,active,failure);
        }
#endif
        native.execute(w,all,missing);
    }
};

// The terminal has fixed capacity, but persist only the initialized prefix
// of each resident table. There is no host traversal of places or edges.
static size_t save(const std::string &path,const Trace &trace) {
    auto h=trace.index;
    check(h.magic==0x314c504c && h.bodies<=MaxBodies && h.events<=Capacity,"event capacity or lowering");
    for (U b=0;b<h.bodies;++b) check(trace.owners[b].loanCount<=PerBody,"place or loan projection");
    check(h.loans<=PerBody*h.bodies,"loan capacity");
    std::ofstream out(path,std::ios::binary);
    size_t bytes=0;
    auto write=[&](const void *data,size_t size) {
        out.write(static_cast<const char*>(data),size);
        bytes+=size;
    };
    write(&h,sizeof(h));
    write(trace.owners,h.bodies*sizeof(OwnerRow));
    write(trace.events,h.events*sizeof(Event));
    write(trace.loans,h.loans*sizeof(Loan));
    out.close();
    check(bool(out),"event write");
    return bytes;
}

template<bool IsTyped> int run(int argc,char **argv) {
    check(argc>=3 && argc<=5,"worker [--typed] input.qin output.o [repeats] [--all|--missing]");
    bool all=!strcmp(argv[argc-1],"--all"), missing=!strcmp(argv[argc-1],"--missing");
    int nargs=argc-(all || missing);
    int reps=nargs==4 ? std::atoi(argv[3]) : 1;
    check((nargs==3 || nargs==4) && reps>0 && reps<=10000,"invalid repeat count");
    auto setting=std::getenv("LEXER_PLACES");
    check(!setting || !strcmp(setting,"on") || !strcmp(setting,"off"),"LEXER_PLACES must be on or off");
    bool enabled=!setting || !strcmp(setting,"on");
    std::string sidecar=std::string(argv[2])+".lpl";
    check(!std::ifstream(argv[2]).good() && !std::ifstream(sidecar).good(),"output already exists");
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=44 && n<=16*1024*1024 && n%4==0,"invalid input size");
    Words input(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(input.data()),n)),"input read");
    auto start=Clock::now();
    U words=input.size();
    Layout l=IsTyped ? frame(input) : infer::reserve<Profile>(input,words);
    check(l.bodies<=MaxBodies,"too many body owners");
    Header h{Magic,l.bodies,l.nodes,begin(l.nodes+l.bodies)+l.adjustments};
    size_t bytes=sizeof(Header)+sizeof(Function)*l.bodies+sizeof(Instruction)*h.slots+sizeof(Interval)*l.bodies;
    Arena<uint64_t> lir(bytes/8);
    Arena<Reach> reach(l.bodies);
    Arena<U> seen(h.slots);
    Arena<Fragment> fragments(h.slots);
    Arena<Plan> plan;
    Arena<U> image(words);
    size_t terminal=enabled ? sizeof(Reply) : sizeof(Output);
    Arena<uint64_t> result(terminal/8);
    std::unique_ptr<uint64_t[]> host(new uint64_t[terminal/8]);
    std::unique_ptr<Arena<Loan>> pending;
    Work w{{image.ptr,l},module(lir.ptr,h),reach.ptr,seen.ptr,fragments.ptr,plan.ptr,
           reinterpret_cast<Output*>(result.ptr)};
    std::conditional_t<IsTyped,Typed,infer::Pipeline<Profile>> pipeline(w);
    size_t total=4*words+bytes+sizeof(Info)*l.nodes+sizeof(Reach)*l.bodies+
        (sizeof(U)+sizeof(Fragment))*h.slots+sizeof(Plan)+terminal+Schedule::extraBytes(l);
    if (!IsTyped) total+=sizeof(infer::State)+sizeof(Tick)*l.bodies+
        sizeof(Adjustment)*infer::SiteAdjustments*l.nodes;
    if (enabled) {
        pending.reset(new Arena<Loan>(PerBody*l.bodies));
        total+=sizeof(Loan)*PerBody*l.bodies;
        pipeline.native.trace=&reinterpret_cast<Reply*>(result.ptr)->trace;
        pipeline.native.pending=pending->ptr;
    }
    std::vector<double> samples;
    double setup=elapsed(start);
    for (int repeat=0;repeat<reps;++repeat) {
        start=Clock::now();
#ifdef __CUDACC__
        CUDA(cudaMemcpy(image.ptr,input.data(),n,cudaMemcpyHostToDevice));
        if (!IsTyped) CUDA(cudaMemset(image.ptr+input.size(),0,4*(words-input.size())));
#else
        std::memcpy(image.ptr,input.data(),n);
        if (!IsTyped) std::memset(image.ptr+input.size(),0,4*(words-input.size()));
#endif
        lir.clear(bytes/8); seen.clear(h.slots); plan.clear(); result.clear(terminal/8);
        pipeline.execute(w,h,all,missing);
#ifdef __CUDACC__
        CUDA(cudaGetLastError());
        CUDA(cudaMemcpy(host.get(),result.ptr,terminal,cudaMemcpyDeviceToHost));
#else
        std::memcpy(host.get(),result.ptr,terminal);
#endif
        samples.push_back(elapsed(start));
    }
    auto &output=*reinterpret_cast<Output*>(host.get());
    size_t eventBytes=0;
    if (enabled) {
        auto &trace=reinterpret_cast<Reply*>(host.get())->trace;
        if (trace.index.magic || !output.error) eventBytes=save(sidecar,trace);
    }
    if (!output.error) {
        check(output.size && output.size<=TextBytes,"empty output");
        std::ofstream out(argv[2],std::ios::binary);
        out.write(reinterpret_cast<char*>(output.object),output.size);
        out.close();
        check(bool(out),"output write");
    }
    printf("{\"events\":%s,\"event_bytes\":%zu,\"arena_bytes\":%zu,\"setup_us\":%.3f,"
           "\"upload_bytes\":%zu,\"output_bytes\":%u,\"terminal_bytes\":%zu,"
           "\"error\":%u,\"at\":%u,\"owner\":%u,\"words\":%u,\"bodies\":[",
           enabled?"true":"false",eventBytes,total,setup,size_t(n),output.size,terminal,
           output.error,output.at,output.owner,output.words);
    for (U j=0;j<output.count;++j) printf("%s%u",j ? "," : "",output.bodies[j]);
    printf("],\"samples_us\":[");
    for (int j=0;j<reps;++j) printf("%s%.3f",j ? "," : "",samples[j]);
    printf("]}\n");
    return output.error ? 1 : 0;
}
} // namespace places

int main(int argc,char **argv) {
    bool typed=argc>1 && !strcmp(argv[1],"--typed");
    return typed ? places::run<true>(argc-1,argv+1) : places::run<false>(argc,argv);
}
