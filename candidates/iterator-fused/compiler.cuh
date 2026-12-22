#pragma once
#define ITERATOR_INFER_LIBRARY
#include "../iterator-infer/worker.cu"
#include "../iterator-batch/requests.cuh"
#include "../iterator-quality/optimize.cuh"

namespace fused {
using namespace token;

struct Iterator : iterator_backend::IteratorBackend {
    MIR_HD static void discover(Context w, bool all, bool missing, const Delivery &pin) {
        // The parallel traversal covers the live iterator graph. Retain the
        // reference walk for explicit whole-library and missing-edge probes.
#ifdef __CUDA_ARCH__
        __shared__ batch::Requests scratch;
        U lane=threadIdx.x, stride=blockDim.x;
#else
        batch::Requests scratch;
        U lane=0, stride=1;
#endif
        if (all || missing) {
            if (!lane) iterator_backend::IteratorBackend::discover(w,all,missing,pin);
            return;
        }
        batch::validate(w,scratch,pin,lane,stride);
    }
};

struct Profile : iterator_infer::Profile {
    static_assert(parallel::Threads>160, "declaration signature check needs lane 160");
    using Backend=Pipeline<Iterator,quality::RegisterPass,parallel::Threads>;
};
} // namespace fused
