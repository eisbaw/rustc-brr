#pragma once
// Included after the candidate schedule and its per-unit Resources.
#include <condition_variable>
#include <memory>
#include <mutex>
#include <random>
#include <sched.h>
#include <string>
#include <thread>

namespace batch {
static U integer(const char *s, U limit, const char *why) {
    check(*s && std::strspn(s,"0123456789")==std::strlen(s),why);
    auto n=std::strtoull(s,nullptr,10);
    check(n<=limit,why);
    return U(n);
}

static Words read(const char *path) {
    std::ifstream in(path,std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=44 && n<=16*1024*1024 && n%4==0,"invalid input size");
    Words input(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(input.data()),n)),"input read");
    return input;
}
static Header header(Layout l) {
    check(l.bodies<=MaxBodies,"too many body owners");
    return {Magic,l.bodies,l.nodes,begin(l.nodes+l.bodies)+l.adjustments};
}

struct Unit {
    Words input;
    U words;
    Layout l;
    Header h;
    Resources resources;
    size_t bytes;
    Arena<uint64_t> lir;
    Arena<Info> info;
    Arena<Reach> reach;
    Arena<U> seen;
    Arena<Fragment> fragments;
    Arena<Plan> plan;
    Arena<Output> result;
    Arena<parallel::Index> index;
    Arena<parallel::Uses> uses;
    Arena<Metadata> meta;
    Output reference{};
    bool initialized=false;
#ifdef __CUDACC__
    Arena<U> upload;
    cudaStream_t stream;
    cudaEvent_t ready;
    U *source;
    Output *answer;
    ~Unit() {
        CUDA(cudaEventDestroy(ready));
        CUDA(cudaStreamDestroy(stream));
        CUDA(cudaFreeHost(answer));
        CUDA(cudaFreeHost(source));
    }
#else
    Output *answer=result.ptr;
    Words image;
#endif
    explicit Unit(const char *path) : input(read(path)),words(input.size()),l(Resources::prepare(input,words)),
        h(header(l)),resources(l),
        bytes(sizeof(Header)+sizeof(Function)*l.bodies+sizeof(Instruction)*h.slots+sizeof(Interval)*l.bodies),
        lir(bytes/8),info(l.nodes),reach(l.bodies),seen(h.slots),fragments(h.slots),
        index(l.bodies),uses(l.nodes)
#ifdef __CUDACC__
        ,upload(words)
#endif
    {
#ifdef __CUDACC__
        CUDA(cudaStreamCreateWithFlags(&stream,cudaStreamNonBlocking));
        CUDA(cudaEventCreateWithFlags(&ready,cudaEventDisableTiming));
        CUDA(cudaMallocHost(&source,4*input.size()));
        CUDA(cudaMallocHost(&answer,sizeof(Output)));
        std::memcpy(source,input.data(),4*input.size());
#else
        if (words>input.size()) image.resize(words);
#endif
    }

    Job descriptor() {
#ifdef __CUDACC__
        Image q{upload.ptr,l};
#else
        Image q{image.empty() ? input.data() : image.data(),l};
#endif
        Work w{q,module(lir.ptr,h),reach.ptr,seen.ptr,fragments.ptr,plan.ptr,result.ptr};
        return resources.job({{w,index.ptr,uses.ptr},meta.ptr},info.ptr,h);
    }

#ifdef __CUDACC__
    void submit(cudaStream_t s) {
        CUDA(cudaMemcpyAsync(upload.ptr,source,4*input.size(),cudaMemcpyHostToDevice,s));
        if (words>input.size())
            CUDA(cudaMemsetAsync(upload.ptr+input.size(),0,4*(words-input.size()),s));
        resources.clear(s);
        CUDA(cudaMemsetAsync(lir.ptr,0,bytes,s));
        CUDA(cudaMemsetAsync(seen.ptr,0,h.slots*sizeof(U),s));
        CUDA(cudaMemsetAsync(plan.ptr,0,sizeof(Plan),s));
        CUDA(cudaMemsetAsync(result.ptr,0,sizeof(Output),s));
        CUDA(cudaMemsetAsync(uses.ptr,0,l.nodes*sizeof(parallel::Uses),s));
        CUDA(cudaMemsetAsync(meta.ptr,0,sizeof(Metadata),s));
    }
    void receive(cudaStream_t s) {
        CUDA(cudaMemcpyAsync(answer,result.ptr,sizeof(Output),cudaMemcpyDeviceToHost,s));
        CUDA(cudaEventRecord(ready,s));
    }
#else
    void execute(Delivery pin, bool fast) {
        if (!image.empty()) {
            std::memcpy(image.data(),input.data(),4*input.size());
            std::memset(image.data()+input.size(),0,4*(words-input.size()));
        }
        resources.clear();
        lir.clear(bytes/8);
        seen.clear(h.slots);
        plan.clear();
        result.clear();
        uses.clear(l.nodes);
        meta.clear();
        compile(descriptor(),pin,fast);
    }
#endif
    void verify(U i) {
        auto &o=*answer;
        check(o.count<=MaxBodies && (o.error ? !o.size : o.size && o.size<=TextBytes),"invalid terminal");
        if (!initialized) {
            reference=o;
            initialized=true;
        } else if (std::memcmp(&o,&reference,sizeof(Output))) {
            fprintf(stderr,"inconsistent unit %u error=%u owner=%u at=%u words=%u bytes=%u\n",
                    i,o.error,o.owner,o.at,o.words,o.size);
            exit(2);
        }
    }

    void report() const {
        auto &o=reference;
        size_t total=words*4+bytes+sizeof(Info)*l.nodes+sizeof(Reach)*l.bodies+
            (sizeof(U)+sizeof(Fragment))*h.slots+sizeof(Plan)+sizeof(Output)+
            resources.extraBytes(l);
        printf("{\"upload_bytes\":%zu,\"terminal_bytes\":%zu,\"arena_bytes\":%zu,"
               "\"error\":%u,\"owner\":%u,\"at\":%u,\"output_bytes\":%u,\"words\":%u,\"bodies\":[",
               input.size()*4,sizeof(Output),total,o.error,o.owner,o.at,o.size,o.words);
        for (U j=0; j<o.count; ++j) printf("%s%u",j ? "," : "",o.bodies[j]);
        printf("]}");
    }
};

enum Policy { Serial, Streams, Grouped, Multicore };
struct Variant {
    Policy policy;
    bool fast;
    const char *name() const {
        switch (policy) {
            case Serial: return "serial";
            case Streams: return "streams";
            case Grouped: return "grouped";
            default: return "multicore";
        }
    }
    void label() const { printf("\"policy\":\"%s\",\"parallel\":%d",name(),int(fast)); }
};

struct Batch {
    Delivery pin=Resources::pin();
    std::vector<std::unique_ptr<Unit>> units;
    double completion[Width];
    U n;
    explicit Batch(U size,char **files) : n(size) {
        for (U i=0; i<n; ++i) {
            units.emplace_back(new Unit(files[i]));
            check(units[i]->input[0]==units.front()->input[0],"cannot mix QIN boundaries");
        }
    }
    void finish(Variant v,const char *folder) {
        for (U i=0; i<n; ++i) {
            units[i]->verify(i);
            if (!folder) continue;
            auto &o=*units[i]->answer;
            auto path=std::string(folder)+"/"+v.name()+"-"+std::to_string(v.fast)+"-"+std::to_string(i)+".o";
            check(!std::ifstream(path).good(),"refusing to overwrite previous object");
            if (!o.error) {
                std::ofstream out(path,std::ios::binary);
                out.write(reinterpret_cast<char*>(o.object),o.size);
                out.close();
                check(bool(out),"output write");
            }
        }
    }
};

#ifdef __CUDACC__
struct Scheduler : Batch {
    using Batch::Batch;
    std::vector<Launch> diagnostic;

    void run(Variant v, Clock::time_point start, Block *trace=nullptr) {
        U width=v.policy==Grouped ? n : 1;
        for (U j=0; j<n; j+=width) {
            auto stream=units[v.policy==Streams ? j : 0]->stream;
            Launch launch{};
            launch.width=width;
            launch.first=j;
            launch.stream=stream;
            launch.grid.pin=pin;
            launch.trace=trace;
            for (U k=0; k<width; ++k) {
                auto &u=*units[j+k];
                u.submit(stream);
                launch.grid.jobs[k]=u.descriptor();
            }
            launch.submit(v.fast);
            for (U k=0; k<width; ++k) units[j+k]->receive(stream);
            if (trace) {
                diagnostic.push_back(launch);
                trace+=launch.count;
            }
        }
        // Host-observed readiness after the submission loop. A queued
        // terminal might be complete before the first poll.
        bool done[Width]={};
        for (U pending=n; pending;) for (U j=0; j<n; ++j) if (!done[j]) {
            auto state=cudaEventQuery(units[j]->ready);
            if (state==cudaErrorNotReady) continue;
            CUDA(state);
            completion[j]=elapsed(start);
            done[j]=true;
            --pending;
        }
    }

    void traces(const std::vector<Variant> &variants) {
        // Trace storage and the diagnostic-only D2H copy are outside
        // every timed region. The grouped grid bounds smaller launches.
        U capacity=0;
        for (U k=0; k<Stages; ++k) {
            U rows=0;
            for (auto &u:units) rows=std::max(rows,blocks(Stage(k),u->descriptor()));
            capacity+=rows*n;
        }
        Arena<Block> records(capacity);
        std::vector<Block> host(capacity);
        bool first=true;
        for (auto v:variants) {
            diagnostic.clear();
            records.clear(capacity);
            CUDA(cudaDeviceSynchronize());
            run(v,Clock::now(),records.ptr);
            finish(v,nullptr);
            CUDA(cudaMemcpy(host.data(),records.ptr,sizeof(Block)*capacity,cudaMemcpyDeviceToHost));
            printf("%s{",first ? "" : ",");
            first=false;
            v.label();
            printf(",\"blocks\":[");
            U pos=0;
            bool comma=false;
            for (auto &l:diagnostic) for (U k=0; k<Stages; ++k)
                for (U b=0; b<l.rows[k]; ++b) for (U j=0; j<l.width; ++j) {
                    auto &r=host[pos++];
                    if (!r.lanes) continue;
                    if (comma) putchar(',');
                    comma=true;
                    printf("[%u,\"%s\",%u,%llu,%llu,%u]",l.first+j,names[k],b,r.start,r.end,r.lanes);
                }
            printf("]}");
        }
    }
};
constexpr Policy policies[]={Serial,Streams,Grouped};
#else
// The same arenas are reused across serial and multicore schedules. A
// generation counter protects submission state and excludes thread creation.
struct Scheduler : Batch {
    std::mutex mutex;
    std::condition_variable changed, barrier;
    std::vector<std::thread> threads;
    U epoch=0, pending=0;
    bool stop=false, fast=false;
    Clock::time_point begin;
    Scheduler(U n,char **files) : Batch(n,files) {
        for (U i=0; i<n; ++i) threads.emplace_back([this,i] {
            std::unique_lock lock(mutex);
            U last=0;
            for (;;) {
                changed.wait(lock,[&]{ return stop || epoch!=last; });
                if (stop) return;
                last=epoch;
                auto start=begin;
                bool policy=fast;
                lock.unlock();
                units[i]->execute(pin,policy);
                completion[i]=elapsed(start);
                lock.lock();
                if (!--pending) barrier.notify_one();
            }
        });
    }
    ~Scheduler() {
        {
            std::lock_guard lock(mutex);
            stop=true;
        }
        changed.notify_all();
        for (auto &t:threads) t.join();
    }
    void run(Variant v,Clock::time_point start) {
        if (v.policy==Multicore) {
            std::unique_lock lock(mutex);
            pending=n;
            begin=start;
            fast=v.fast;
            ++epoch;
            changed.notify_all();
            barrier.wait(lock,[&]{ return pending==0; });
        } else {
            for (U i=0; i<n; ++i) {
                units[i]->execute(pin,v.fast);
                completion[i]=elapsed(start);
            }
        }
    }
    void traces(const std::vector<Variant> &) {}
};
constexpr Policy policies[]={Serial,Multicore};
#endif

static void durations(const char *key, const double *values, U n) {
    printf(",\"%s\":[",key);
    for (U j=0; j<n; ++j) printf("%s%.3f",j ? "," : "",values[j]);
    putchar(']');
}

static int benchmark(int argc, char **argv,const char *once=nullptr) {
    check(argc>=4 && argc<=3+int(Width),"worker OUTDIR REPEATS inputs.qin ... (1 to 8 units)");
    U reps=integer(argv[2],1000,"bad repeat count"), n=argc-3;
    check(reps,"zero repeats");
    auto env=std::getenv("BATCH_ADMISSION_US");
    U wait=env ? integer(env,1000000,"invalid admission timeout") : 0;
    check(!wait || wait>=100*(n-1),"admission timeout precedes a unit");
    auto t=Clock::now();
    Scheduler scheduler(n,argv+3);
    printf("{\"setup_us\":%.3f,\"affinity\":[",elapsed(t));
    cpu_set_t cores;
    check(!sched_getaffinity(0,sizeof(cores),&cores),"sched_getaffinity failed");
    bool first=true;
    for (int i=0; i<CPU_SETSIZE; ++i) if (CPU_ISSET(i,&cores)) {
        printf("%s%d",first ? "" : ",",i);
        first=false;
    }
    printf("],\"samples\":[");
    std::vector<Variant> variants;
    for (Policy p:policies) for (bool fast:Resources::variants) {
        Variant candidate{p,fast};
        if (!once || !strcmp(once,candidate.name())) variants.push_back(candidate);
    }
    check(!variants.empty(),"unsupported one-shot policy");
    if (once) reps=0;
    std::mt19937 rng(104);
    first=true;
    for (U rep=0; rep<=reps; ++rep) {
        if (rep) std::shuffle(variants.begin(),variants.end(),rng);
        for (auto v:variants) {
            Clock::time_point arrived[Width];
            if (wait) {
                arrived[0]=Clock::now();
                for (U i=1; i<n; ++i) {
                    while (elapsed(arrived[0])<100*i) {}
                    arrived[i]=Clock::now();
                }
                while (elapsed(arrived[0])<wait) {}
            }
            auto start=Clock::now();
            scheduler.run(v,start);
            double wall=elapsed(start);
            scheduler.finish(v,rep==reps ? argv[1] : nullptr);
            printf("%s{\"rep\":%u,\"wall_us\":%.3f,",first ? "" : ",",rep,wall);
            first=false;
            v.label();
            durations("completion_us",scheduler.completion,n);
            double waits[Width]={};
            if (wait) for (U i=0; i<n; ++i)
                waits[i]=std::chrono::duration<double,std::micro>(start-arrived[i]).count();
            durations("wait_us",waits,n);
            putchar('}');
        }
    }
    printf("],\"units\":[");
    for (U i=0; i<n; ++i) {
        if (i) putchar(',');
        scheduler.units[i]->report();
    }
    printf("],\"traces\":[");
    if (!once) scheduler.traces(variants);
    puts("]}");
    return 0;
}
} // namespace batch
