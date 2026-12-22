#include "schedule.cuh"

namespace batch {
struct Resources {
    static constexpr bool variants[]={false,true};
    explicit Resources(Layout) {}
    static Layout prepare(const Words &input,U &) { return frame(input); }
    static Delivery pin() { return readDelivery(); }
    static size_t extraBytes(Layout l) { return iterator_backend::Schedule::extraBytes(l); }
    Job job(Context w,Info *info,Header h) {
        auto l=w.q.l;
        return {w,info,h,std::max({l.fields,l.adjustments,l.bindings,l.patterns})};
    }
#ifdef __CUDACC__
    void clear(cudaStream_t) {}
#else
    void clear() {}
#endif
};
} // namespace batch

#include "launcher.cuh"

int main(int argc, char **argv) { return batch::benchmark(argc,argv); }
