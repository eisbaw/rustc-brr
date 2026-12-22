// Device-resident resolved lexer. Each X coordinate is one complete
// compilation unit. All Y blocks process that unit's own indexed graph.
#if !defined(GPU_LEXER_COHORT) || !defined(GPU_GRAPH_XID) || !defined(__CUDACC__)
#error "lexer-cohort requires the CUDA graph worker"
#endif
#include <condition_variable>
#include <memory>
#include <mutex>
#include <poll.h>
#include <string>
#include <sys/syscall.h>
#include <thread>
#include <unistd.h>

extern "C" void retainGraphLexer(const void *, const void *, unsigned);
#define GPU_ORIGINAL_LEXER_EXPORTS
#define LEXER_RUNTIME_MIR_LIBRARY
#include "../lexer-runtime-mir/worker.cu"
#include "../lexer-wide/schedule.cuh"
#include "storage.cuh"
#include "trace.cuh"
#include "../lexer-dataflow/facts.cuh"

namespace cohort {
struct Config {
    bool grouped, trace, cancel;
    U wait;
    static bool flag(const char *name) {
        const char *value=std::getenv(name);
        check(!value || !std::strcmp(value,"1"),name);
        return value;
    }
    Config() {
        auto mode=std::getenv("GPU_LEXER_SCHEDULE");
        check(mode && (!std::strcmp(mode,"slots") || !std::strcmp(mode,"grouped")),
              "expected GPU_LEXER_SCHEDULE=slots or grouped");
        grouped=!std::strcmp(mode,"grouped");
        trace=flag("GPU_LEXER_TRACE");
        cancel=flag("GPU_LEXER_CANCEL_TEST");
        check(!cancel || trace,"lexer cancellation test requires tracing");
        auto text=std::getenv("GPU_LEXER_WAIT_US");
        wait=text ? readWord(text) : 500;
        check(wait<=50000,"lexer wait exceeds 50000 us");
    }
};

struct Group {
    Request *items[Width]{};
    U count=0;
    bool complete=false;
    std::exception_ptr failure;
    std::condition_variable changed;

    void run(const Config &config) {
        Launch launch{};
        launch.stream=items[0]->storage.stream;
        launch.width=count;
        launch.grid.pin=readDelivery();
        check(!*launch.grid.pin.entry,"lexer cohort requires independent pinned imports");
        auto start=Clock::now();
        for (U j=0;j<count;++j) {
            auto &r=*items[j];
            r.wait=std::chrono::duration<double,std::micro>(start-r.arrived).count();
            r.tid=syscall(SYS_gettid);
            r.leader=items[0]->job.nonce;
            r.index=j;
            r.width=count;
            launch.grid.jobs[j]=r.job;
        }
        std::unique_ptr<Trace> trace;
        if (config.trace) {
            trace=std::make_unique<Trace>(launch);
            launch.trace=trace->device;
        }
        for (U j=0;j<count;++j) items[j]->send(launch.stream);
        launch.submit(false);
        if (config.cancel) {
            for (U j=0;j<count;++j) {
                auto &r=*items[j];
                fprintf(stderr,"lexer_issued leader=%llu nonce=%llu slot=%d\n",
                        r.leader,r.job.nonce,r.slot);
            }
            fflush(stderr);
            std::this_thread::sleep_for(std::chrono::milliseconds(50));
        }
        for (U j=0;j<count;++j) items[j]->receive(launch.stream);
        CUDA(cudaStreamSynchronize(launch.stream));
        if (trace) trace->verify(launch,items);
    }
};

// Only fully prepared jobs enter the queue. A service thread retains its
// own storage and graph lease until completion. The leader detaches the
// group before submitting, allowing the next arrivals to run independently.
class Queue {
    std::mutex gate;
    std::shared_ptr<Group> filling;
public:
    void submit(Request &r,const Config &config) {
        r.arrived=Clock::now();
        if (!config.grouped || !config.wait) {
            Group single;
            single.items[single.count++]=&r;
            single.run(config);
            return;
        }

        std::unique_lock lock(gate);
        if (!filling) filling=std::make_shared<Group>();
        auto g=filling;
        g->items[g->count++]=&r;
        if (g->count==1) {
            auto deadline=r.arrived+std::chrono::microseconds(config.wait);
            g->changed.wait_until(lock,deadline,[&]{return g->count==Width;});
            if (filling==g) filling.reset();
            lock.unlock();
            try {
                g->run(config);
            } catch (...) {
                CUDA(cudaStreamSynchronize(r.storage.stream));
                g->failure=std::current_exception();
            }
            lock.lock();
            g->complete=true;
            g->changed.notify_all();
        } else {
            if (g->count==Width) {
                filling.reset();
                g->changed.notify_all();
            }
            g->changed.wait(lock,[&]{return g->complete;});
        }
        if (g->failure) std::rethrow_exception(g->failure);
    }
};

int compile(const std::string &path, FILE *report, Tick nonce, int slot, int fd) {
    static const Config config;
    static Queue queue;
    std::ifstream in(path+"/input.qin",std::ios::binary|std::ios::ate);
    auto n=in.tellg();
    check(n>=44 && n<=16*1024*1024 && n%4==0,"invalid cohort QIN4 size");
    Words input(n/4);
    check(bool(in.seekg(0).read(reinterpret_cast<char*>(input.data()),n)),"cohort input read");
    auto destination=path+"/native.o";
    check(!std::ifstream(destination).good(),"cohort output already exists");

    auto start=Clock::now();
    static thread_local Storage storage;
    Request r(storage,slot,nonce,input);
#ifdef GPU_LEXER_DATAFLOW
    if (auto fault=std::getenv("GPU_LEXER_FLOW_FAULT")) {
        const char *names[]={"swap","missing","duplicate","cycle","full","late"};
        for (U j=0;j<dataflow::Late;++j)
            if (!std::strcmp(names[j],fault)) r.job.extent=j+1;
        check(r.job.extent,"unknown dataflow fault");
        fprintf(stderr,"lexer_fault nonce=%llu name=%s\n",nonce,fault);
    }
#endif
    double setup=elapsed(start);
    start=Clock::now();
    queue.submit(r,config);
    auto &o=*storage.answer;
    pollfd peer{fd,0,0};
    int rc;
    do { rc=poll(&peer,1,0); } while (rc<0 && errno==EINTR);
    check(rc==0,"lexer cohort client disconnected");
    check(o.count<=MaxBodies,"invalid cohort body count");
    if (!o.error && std::getenv("GPU_LEXER_FACTS")) dumpFacts(r,path);
    if (!o.error) {
        check(o.size && o.size<=TextBytes,"invalid cohort output size");
        // This is the slot's own thread again, with its original graph lease.
        retainGraphLexer(r.job.w.out->object,o.object,o.size);
    }
    double us=elapsed(start);
    if (!o.error) {
        std::ofstream out(destination,std::ios::binary);
        out.write(reinterpret_cast<char*>(o.object),o.size);
        out.close();
        check(bool(out),"cohort output write");
    }
    fprintf(report,"{\"arena_bytes\":%zu,\"setup_us\":%.3f,\"upload_bytes\":%zu,"
            "\"output_bytes\":%u,\"terminal_bytes\":%zu,\"error\":%u,\"at\":%u,"
            "\"owner\":%u,\"words\":%u,\"bodies\":[",
            r.arena,setup,r.upload,o.error ? 0u : o.size,sizeof(o),o.error,o.at,o.owner,o.words);
    for (U i=0;i<o.count;++i) fprintf(report,"%s%u",i ? "," : "",o.bodies[i]);
    fprintf(report,"],\"samples_us\":[%.3f],\"cohort\":{\"leader\":%llu,\"nonce\":%llu,"
            "\"slot\":%d,\"index\":%u,\"width\":%u,\"wait_us\":%.3f,\"capacity_bytes\":%zu,"
            "\"pinned_bytes\":%zu,\"reused\":%s,\"tid\":%ld}}\n",
            us,r.leader,nonce,slot,r.index,r.width,r.wait,storage.bytes,
            storage.pinned+sizeof(o),r.reused ? "true" : "false",r.tid);
    return o.error ? 1 : 0;
}
} // namespace cohort

extern "C" int compileCohort(const char *path, FILE *report, unsigned long long nonce, int slot, int fd) {
    return cohort::compile(path,report,nonce,slot,fd);
}
