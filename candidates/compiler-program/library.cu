#include <string>

#ifndef LEXER_RUNTIME_MIR_LIBRARY
#include "../lexer-quality/registers.cuh"
struct ProgramLibrary : lexer_resolved::Profile {
    using Backend=lexer_library::Scheduled<lexer_quality::RegisterPass>;
};
#endif

// Same-user local control channel. The server receives a single directory,
// never an arbitrary output path. Trust and ownership match the LPB1 service.
extern "C" int compileLibrary(bool typed, const char *path, FILE *report) {
    std::string in=std::string(path)+"/input.qin";
    std::string out=std::string(path)+"/native.o";
    char name[]="library", repetitions[]="1";
    char *args[]={name,in.data(),out.data(),repetitions,nullptr};
    return typed ? native::runWithReport<ProgramLibrary::Backend,true>(4,args,report)
                 : infer::runWithReport<ProgramLibrary>(4,args,report);
}
