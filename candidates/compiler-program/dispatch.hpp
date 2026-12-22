#pragma once
#include <string>
#ifdef GPU_LEXER_COHORT
extern "C" int compileCohort(const char *, FILE *, unsigned long long, int, int);
#else
extern "C" int compileLibrary(bool, const char *, FILE *);
#endif

// The ordinary GPU7 program uses the full binary IPC frame. A separate
// library opcode shares that local IPC protocol and CUDA context.
// A fixed directory root is supplied at process startup by the experiment.
static bool libraryRequest(int fd, const ipc::Frame &request, const std::vector<U> &words,
                           int slot, int64_t accepted, int64_t received) {
    constexpr U Library=0x3142504c; // LPB1
    if (words[0]!=Library) return false;
    auto root=getenv("LPB_ATTEMPTS");
    U bytes=words[2];
    if (!root || !getenv("LEXER_LOCKED") || request.flags || words[1]>1 || !bytes ||
        bytes>128 || (bytes+3)/4+3!=words.size()) fail("bad library frame");
    std::string tag(reinterpret_cast<const char*>(words.data()+3),bytes);
    if (tag.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_")!=std::string::npos)
        fail("bad library attempt");
    std::string path=std::string(root)+"/"+tag;
    char data[4096]{};
    FILE *stream=fmemopen(data,sizeof data,"w");
    if (!stream) fail("library report buffer");
    auto begin=ipc::now();
    auto closeReport = [](FILE *file) { fclose(file); };
    std::unique_ptr<FILE, decltype(closeReport)> guard(stream, closeReport);
#ifdef GPU_LEXER_COHORT
    if (words[1]) fail("lexer cohort requires resolved QIN4");
    int status=compileCohort(path.c_str(),stream,request.nonce,slot,fd);
#else
    int status=compileLibrary(words[1],path.c_str(),stream);
#endif
    guard.release();
    if (fclose(stream) || (status!=0 && status!=1)) fail("library invocation");
    auto end=ipc::now();
    ipc::Frame reply=request;
    reply.bytes=strlen(data);
    if (!reply.bytes || data[reply.bytes-1]!='\n' ||
        !ipc::transfer(fd,&reply,sizeof reply,end+3000000,true) ||
        !ipc::transfer(fd,data,reply.bytes,end+3000000,true)) fail("library delivery");
    printf("library nonce=%llu tid=%ld typed=%u begin=%lld complete=%lld status=%d tag=%s "
           "slot=%d sent=%lld accepted=%lld received=%lld\n",
           (unsigned long long)request.nonce,syscall(SYS_gettid),words[1],
           (long long)begin,(long long)end,status,tag.c_str(),slot,
           (long long)request.sent,(long long)accepted,(long long)received);
    fflush(stdout);
    return true;
}
