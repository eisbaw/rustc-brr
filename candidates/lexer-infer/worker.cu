#include "pipeline.cuh"
#include <type_traits>

namespace infer {
static void facts(Work w, Header h, U words, size_t bytes, Info *info);

template<class B, class = void> struct ReportsArena : std::false_type {};
template<class B> struct ReportsArena<B, std::void_t<decltype(B::extraBytes(Layout{}))>>
    : std::true_type {};

template<class Profile> int runWithReport(int argc,char **argv, FILE *report) {
    check(argc>=3 && argc<=5,"worker input.qin output.o [repeats] [--all|--missing|--facts]");
    bool all=!strcmp(argv[argc-1],"--all"), missing=!strcmp(argv[argc-1],"--missing");
    bool diagnostic=!strcmp(argv[argc-1],"--facts");
    check(!diagnostic || report==stdout,"facts require a standalone worker");
    int nargs=argc-(all || missing || diagnostic);
    int reps=nargs==4 ? std::atoi(argv[3]) : 1;
    check((nargs==3 || nargs==4) && reps>0 && reps<=10000,"invalid repeat count");
    std::ifstream in(argv[1],std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=44 && n<=16*1024*1024 && n%4==0,"invalid input size");
    Words input(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(input.data()),n)),"input read");
    check(!std::ifstream(argv[2]).good(),"output already exists");
    auto start=Clock::now();
    U words;
    Layout l=reserve<Profile>(input,words);
    Header h{Magic,l.bodies,l.nodes,begin(l.nodes+l.bodies)+l.adjustments};
    size_t bytes=sizeof(Header)+sizeof(Function)*l.bodies+sizeof(Instruction)*h.slots+sizeof(Interval)*l.bodies;
    Arena<uint64_t> lir(bytes/8);
    Arena<Reach> reach(l.bodies);
    Arena<U> seen(h.slots);
    Arena<Fragment> fragments(h.slots);
    Arena<Plan> plan;
    Arena<Output> result;
    Arena<U> image(words);
    Output output{};
    Image q{image.ptr,l};
    auto m=module(lir.ptr,h);
    Work w{q,m,reach.ptr,seen.ptr,fragments.ptr,plan.ptr,result.ptr};
    Pipeline<Profile> pipeline(w);
#ifdef GPU_CHECK_PUBLICATION_BATCH
    PublicationBatch batch;
#endif
    std::vector<double> samples;
    double setup=elapsed(start);
    for (int repeat=0; repeat<reps; ++repeat) {
        start=Clock::now();
#ifdef __CUDACC__
        CUDA(cudaMemcpy(image.ptr,input.data(),n,cudaMemcpyHostToDevice));
        CUDA(cudaMemset(image.ptr+input.size(),0,4*(words-input.size())));
#else
        std::memcpy(image.ptr,input.data(),n);
        std::memset(image.ptr+input.size(),0,4*(words-input.size()));
#endif
        lir.clear(bytes/8); seen.clear(h.slots); plan.clear(); result.clear();
        pipeline.execute(w,h,all,missing);
#ifdef __CUDACC__
        CUDA(cudaGetLastError());
        CUDA(cudaMemcpy(&output,result.ptr,sizeof(output),cudaMemcpyDeviceToHost));
#else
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
    if constexpr (ReportsArena<typename Profile::Backend>::value) {
        size_t arena=sizeof(U)*words+bytes+sizeof(Reach)*l.bodies+
            (sizeof(U)+sizeof(Fragment))*h.slots+sizeof(Plan)+sizeof(Output)+
            (sizeof(Info)+SiteAdjustments*sizeof(Adjustment))*l.nodes+
            sizeof(State)+sizeof(Tick)*l.bodies+Profile::Backend::extraBytes(l);
        fprintf(report,"\"arena_bytes\":%zu,",arena);
    }
    fprintf(report,"\"setup_us\":%.3f,\"upload_bytes\":%zu,\"output_bytes\":%u,\"terminal_bytes\":%zu,"
           "\"error\":%u,\"at\":%u,\"owner\":%u,\"words\":%u,\"bodies\":[",
           setup,size_t(n),output.size,sizeof(output),output.error,output.at,output.owner,output.words);
    for (U j=0; j<output.count; ++j) fprintf(report,"%s%u",j ? "," : "",output.bodies[j]);
    fprintf(report,"],\"samples_us\":[");
    for (int j=0; j<reps; ++j) fprintf(report,"%s%.3f",j ? "," : "",samples[j]);
    fprintf(report,"]");
    if (diagnostic && !output.error) facts(w,h,words,bytes,pipeline.info.ptr);
    fputs("}\n",report);
    return output.error ? 1 : 0;
}

template<class Profile> int run(int argc,char **argv) {
    return runWithReport<Profile>(argc,argv,stdout);
}
} // namespace infer

#ifndef INFER_LIBRARY
int main(int argc,char **argv) { return infer::run<infer::EscapeProfile>(argc,argv); }
#endif

namespace infer {
// Separate diagnostic invocation only, after terminal publication. Retain
// reserved rows (especially adjustment and environment slots) so PCs and
// closure indices can be followed directly by an offline verifier.
struct Rows {
    bool first=true;
    explicit Rows(const char *name) { printf(",\"%s\":[",name); }
    template<class T> void add(const T &row,U index=None) {
        U data[sizeof(T)/4];
        std::memcpy(data,&row,sizeof(row));
        printf("%s[",first ? "" : ",");
        first=false;
        if (index!=None) printf("%u,",index);
        for (U j=0; j<sizeof(T)/4; ++j) printf("%s%u",j ? "," : "",data[j]);
        printf("]");
    }
    ~Rows() { printf("]"); }
};
static void facts(Work w,Header h,U words,size_t bytes,Info *info) {
    auto l=w.q.l;
#ifdef __CUDACC__
    Words image(words);
    std::vector<uint64_t> lir(bytes/8);
    std::vector<Info> sites(l.nodes);
    CUDA(cudaMemcpy(image.data(),w.q.p,words*4,cudaMemcpyDeviceToHost));
    CUDA(cudaMemcpy(lir.data(),reinterpret_cast<Header*>(w.m.fn)-1,bytes,cudaMemcpyDeviceToHost));
    CUDA(cudaMemcpy(sites.data(),info,sizeof(Info)*l.nodes,cudaMemcpyDeviceToHost));
    w.q.p=image.data();
    w.m=module(lir.data(),h);
    info=sites.data();
#else
    (void)h; (void)words; (void)bytes;
#endif
    Image q=w.q;
    { Rows r("types"); for (U j=1; j<=l.types; ++j) r.add(q.type(j)); }
    { Rows r("parameters"); for (U j=0; j<TypeArgs*l.types+4*l.nodes; ++j) r.add(q.param(j)); }
    { Rows r("sites"); for (U j=0; j<l.nodes; ++j) r.add(q.site(j)); }
    { Rows r("targets"); for (U i=0; i<l.nodes; ++i)
        if (q.typed(i)[5]) r.add(Row<3>{{i,q.typed(i)[4],q.typed(i)[5]}}); }
    { Rows r("bindings"); for (U j=0; j<l.nodes; ++j) if (info[j].binding!=None) r.add(q.binding(j)); }
    { Rows r("fields"); for (U j=0; j<l.nodes; ++j)
        if (info[j].field!=None) r.add(Row<2>{{j,info[j].field}}); }
    { Rows r("adjustments"); for (U j=0; j<l.adjustments; ++j) r.add(q.adj(j)); }
    { Rows r("captures"); for (U j=0; j<l.captures; ++j) r.add(q.capture(j)); }
    { Rows r("functions"); for (U j=0; j<l.bodies; ++j) r.add(w.m.fn[j]); }
    { Rows r("instructions"); for (U j=1; j<w.m.slots; ++j) if (w.m.code[j].op) r.add(w.m.code[j],j); }
}
} // namespace infer
