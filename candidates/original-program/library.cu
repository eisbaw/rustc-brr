// Same LPB1 entry and GPU7 backend, using the original rustc_lexer exports.
#ifdef GPU_GRAPH_XID
extern "C" void retainGraphLexer(const void *, const void *, unsigned);
#endif
#define GPU_ORIGINAL_LEXER_EXPORTS
#define LEXER_RUNTIME_MIR_LIBRARY
#include "../lexer-runtime-mir/worker.cu"

struct ProgramLibrary : lexer_resolved::Profile {
    using Backend=runtime_mir::Schedule;
};
#include "../compiler-program/library.cu"
