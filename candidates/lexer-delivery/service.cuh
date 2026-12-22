#pragma once
#include <iostream>

template<int (*run)(int,char **)> int serveRequests() {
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
        int rc=run(4,argv);
        std::cout << std::flush;
        // A compiler rejection has already sent a terminal error record.
        // Only infrastructure or protocol failures end the service.
        if (rc!=0 && rc!=1) return rc;
    }
    return std::cin.eof() ? 0 : 2;
}

template<class Schedule> int serve() {
    return serveRequests<native::run<Schedule>>();
}
