// One immutable binary. The service lifetime fixes the cleanup policy.
#define GPU_ORIGINAL_LEXER_EXPORTS
#define GPU_INLINE_MIR
#define GPU_SWITCH_INLINE_MIR
#define LEXER_RUNTIME_MIR_LIBRARY
#include "../lexer-runtime-mir/worker.cu"
#include "../lexer-delivery/service.cuh"

struct Entry : lexer_resolved::Profile { using Backend=runtime_mir::Schedule; };

static int resident(int argc,char **argv) {
    const char *entry=std::getenv("LEXER_NONCE");
    bool direct=std::getenv("RUSTC_GPU_INLINE_MIR")!=nullptr;
    bool typed=entry && !strcmp(entry,direct ? "typed@direct" : "typed@cleanup");
    bool resolved=entry && !strcmp(entry,direct ? "resolved@direct" : "resolved@cleanup");
    for (auto k:{"LEXER_NONCE","LEXER_XID_LOW","LEXER_XID_HIGH","LEXER_XID_SVH"})
        if (unsetenv(k)) return 2;
    if (!typed && !resolved) {
        std::cout << "{\"error\":435,\"reason\":\"LRM1 worker policy mismatch\"}\n";
        return 1;
    }
    if (setenv("LEXER_LOCKED","1",1)) return 2;
    if (typed) return native::run<Entry::Backend,true>(argc,argv);
    return infer::run<Entry>(argc,argv);
}

int main(int argc,char **) {
    const char *mode=std::getenv("RUSTC_GPU_INLINE_MIR");
    if (argc!=1 || (mode && strcmp(mode,"1"))) return 2;
    return serveRequests<resident>();
}
