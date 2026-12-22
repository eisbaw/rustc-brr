// Export the original MIR with cleanup-free calls propagating unwinds directly.
#define GPU_ORIGINAL_LEXER_EXPORTS
#define GPU_INLINE_MIR
#include "../lexer-runtime-mir/worker.cu"
