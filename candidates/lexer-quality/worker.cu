#include "../lexer-library/publication.cuh"
#include "../iterator-quality/optimize.cuh"

namespace lexer_quality {
using namespace token;

// Escape callbacks have a separate frame and fixup convention. Only
// iterator fragments use the stack slots understood by this pass.
#ifdef __CUDACC__
__global__ void optimizeIterator(Context w) {
    __shared__ quality::Scratch scratch;
    if (!w.out->error && w.plan->live[blockIdx.x]==lexer_module::Iterator)
        quality::transform(w,blockIdx.x,scratch,threadIdx.x,blockDim.x);
}
#endif
struct RegisterPass {
    static void run(Context w) {
#ifdef __CUDACC__
        optimizeIterator<<<w.q.l.bodies,parallel::Threads>>>(w);
#else
        quality::Scratch scratch;
        for (U b=0;b<w.q.l.bodies;++b)
            if (!w.out->error && w.plan->live[b]==lexer_module::Iterator)
                quality::transform(w,b,scratch,0,1);
#endif
    }
};
}
struct Entry : lexer_resolved::Profile {
    using Backend=lexer_library::Scheduled<lexer_quality::RegisterPass>;
};
#include "../lexer-library/main.cuh"
