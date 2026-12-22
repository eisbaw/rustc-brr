#include "schedule.cuh"
#include <memory>

namespace batch {
// Typed jobs never allocate inference storage. A QIN4 job also reserves
// fresh tables after the upload, included in Unit::words by reserve().
struct Inference {
    Arena<infer::State> state;
    Arena<Adjustment> pending;
    Arena<Tick> refused;
    explicit Inference(Layout l): pending(infer::SiteAdjustments*l.nodes),refused(l.bodies) {}
    static size_t bytes(Layout l) {
        return sizeof(infer::State)+sizeof(Adjustment)*infer::SiteAdjustments*l.nodes+sizeof(Tick)*l.bodies;
    }
};

struct Resources {
    static constexpr bool variants[]={false};
    Arena<derives::Code> code;
    Arena<lexer_library::Tables> tables;
    std::unique_ptr<Inference> inference;

    static Layout prepare(const Words &input,U &words) {
        if (input.front()==0x344e4951) return infer::reserve<Profile>(input,words);
        return frame(input);
    }
    static Delivery pin() {
        auto dep=readDelivery();
        check(!*dep.entry && !std::getenv("LEXER_LOCKED"),"expected standalone unwind profile");
        std::strcpy(dep.svh,"Svh { hash: Fingerprint(10913621490991053555, 301643962575885584) }");
        return dep;
    }
    explicit Resources(Layout l) : code(l.bodies) {
        // QIN4 stores its freshly inferred type tables after declarations,
        // whereas QIN5 serializes the typed sites before the string pool.
        if (l.typed>l.strings) inference.reset(new Inference(l));
    }
    size_t extraBytes(Layout l) const {
        return lexer_library::Schedule::extraBytes(l)+(inference ? Inference::bytes(l) : 0);
    }
    Job job(Context w,Info *info,Header h) {
        auto l=w.q.l;
        Job j{w,info,h,std::max({l.fields,l.adjustments,l.bindings,l.patterns}),
              code.ptr,tables.ptr,nullptr,nullptr,nullptr};
        if (inference) {
            j.state=inference->state.ptr;
            j.pending=inference->pending.ptr;
            j.refused=inference->refused.ptr;
        }
        return j;
    }
#ifdef __CUDACC__
    void clear(cudaStream_t stream) {
        if (inference) CUDA(cudaMemsetAsync(inference->state.ptr,0,sizeof(infer::State),stream));
    }
#else
    void clear() { if (inference) inference->state.clear(); }
#endif
};
} // namespace batch

#include "../iterator-batch/launcher.cuh"

int main(int argc,char **argv) {
    return batch::benchmark(argc,argv,std::getenv("LEXER_WIDE_ONCE"));
}
