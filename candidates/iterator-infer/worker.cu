#include "check.cuh"
#define INFER_LIBRARY
#include "../lexer-infer/worker.cu"

namespace iterator_infer {
struct Profile {
    using Backend=iterator_backend::Schedule;
    static constexpr U Trailer=8, Adjustments=1024;
    static U types(U) { return EndTypes-1; }
    static void trailer(const U *p) { check(p[0]==0x31444349,"invalid iterator declarations"); }
    MIR_HD static void schema(Syntax q) {
        // Empty-crate reader supplies from_fn, FnMut, Iterator for FromFn,
        // str Index, range SliceIndex, Iterator and Clone impls for Chars.
        constexpr U required[]={iterator_backend::FromFn,4859,10862,16960,17008,16686,47454};
        auto facts=q.p+q.l.typed-Trailer;
        for (U j=1; j<Trailer; ++j) if (required[j-1]!=facts[j]) return;
        Environment{q}.load();
    }
    MIR_HD static Signature signature(Syntax q,U b) { return Environment{q}.read(b); }
    MIR_HD static void infer(Syntax q,U b) { TokenCheck{{q,b,0,0,None,0}}.analyze(); }
};
} // namespace iterator_infer

#ifndef ITERATOR_INFER_LIBRARY
int main(int argc,char **argv) { return infer::run<iterator_infer::Profile>(argc,argv); }
#endif
