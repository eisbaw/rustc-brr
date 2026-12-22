#include "../lexer-delivery/service.cuh"

static int compile(bool typed,int argc,char **argv) {
    if (typed) return native::run<Entry::Backend,true>(argc,argv);
    return infer::run<Entry>(argc,argv);
}

// A resident request chooses the boundary. The pinned Cargo profile
// validates the dependency in the packet before issuing any native calls.
static int resident(int argc,char **argv) {
    const char *entry=std::getenv("LEXER_NONCE");
    if (!entry || (strcmp(entry,"typed") && strcmp(entry,"resolved"))) return 2;
    bool typed=!strcmp(entry,"typed");
    for (auto k:{"LEXER_NONCE","LEXER_XID_LOW","LEXER_XID_HIGH","LEXER_XID_SVH"})
        if (unsetenv(k)) return 2;
    if (setenv("LEXER_LOCKED","1",1)) return 2;
    return compile(typed,argc,argv);
}

int main(int argc,char **argv) {
    if (argc==1) return serveRequests<resident>();
    bool typed=!strcmp(argv[1],"--typed");
    return compile(typed,argc-int(typed),argv+int(typed));
}
