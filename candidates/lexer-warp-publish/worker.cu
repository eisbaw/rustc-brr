// Same projected inputs, specialized MIR and ELF as lexer-publish.
#define GPU_CHECK_PUBLICATION_BATCH
#ifdef __CUDACC__
#define GPU_LEXER_DATAFLOW
#define GPU_WARP_PUBLISH
#endif
#include "../lexer-publish/worker.cu"

#ifdef __CUDACC__
#include "../lexer-dataflow/inference.cuh"
#include "../lexer-dataflow/locals.cuh"

namespace infer {
__global__ void inferOwners(Syntax q) {
    __shared__ dataflow::Inference scratch;
    dataflow::Workload work{};
    dataflow::solve(q, blockIdx.x, scratch, dataflow::Clean, work, false);
}
__global__ void publishAdjustments(Syntax q) {
    dataflow::Workload work{};
    dataflow::publish(q, blockIdx.x, work);
}
} // namespace infer

namespace runtime_mir {
__global__ void runtimeLocals(Runtime e) {
    __shared__ U predecessors[MaxPCs + 1];
    dataflow::Workload work{};
    dataflow::declare(e, blockIdx.x, predecessors, dataflow::Clean, work, false);
}
} // namespace runtime_mir
#endif
