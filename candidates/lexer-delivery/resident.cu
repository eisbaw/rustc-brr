// One CUDA context per session. Every request opens a fresh image, creates
// its own arenas and publishes its own new object, as in the cold worker.
#define LEXER_LIBRARY
#include "../lexer-token/worker.cu"
#include <iostream>

int main() {
#ifdef __CUDACC__
    if (cudaFree(nullptr)!=cudaSuccess) return 2;
#endif
    std::cout << "ready\n" << std::flush;
    std::string nonce, in, out;
    while (std::getline(std::cin,nonce)) {
        if (!std::getline(std::cin,in) || !std::getline(std::cin,out)) return 2;
        if (setenv("LEXER_NONCE",nonce.c_str(),1)) return 2;
        char name[]="resident", repeat[]="1";
        char *argv[]={name,in.data(),out.data(),repeat,nullptr};
        int rc=native::run<token::Schedule>(4,argv);
        std::cout << std::flush;
        if (rc) return rc;
    }
}
