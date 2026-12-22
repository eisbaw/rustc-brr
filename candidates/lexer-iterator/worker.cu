#ifndef LEXER_ITERATOR_WORKER
#define LEXER_ITERATOR_WORKER
#include "select.cuh"

namespace iterator_backend {
struct IteratorBackend {
    MIR_HD static void discover(Context w, bool all, bool missing, const Delivery &pin) {
        Schema{w}.discover(all,missing,pin);
    }
    MIR_HD static void lower(Context w, U b, U pc) {
        Selector{{{w,b,w.fragments[pc]}}}.lower(pc);
    }
    MIR_HD static void link(Context w, const Delivery &pin) {
        linkImports(w,pin,"gpu_xid_start","gpu_xid_continue");
    }
    MIR_HD static void linkImports(Context w, const Delivery &pin,
                                   const char *start, const char *cont) {
        char ctor[sizeof("gpu_tokenize_")+32]="gpu_tokenize";
        char next[sizeof("gpu_iterator_next_")+32]="gpu_iterator_next";
        if (*pin.entry) {
            auto suffix=pin.entry+sizeof("gpu_first_token")-1;
            for (U j=0; j<34; ++j) {
                ctor[sizeof("gpu_tokenize")-1+j]=suffix[j];
                next[sizeof("gpu_iterator_next")-1+j]=suffix[j];
            }
        }
        token::link(w,ctor,next,start,cont);
    }
    MIR_HD static void encode(Context w, U b, U lane) {
        encodeBody(w,b,lane);
        if (!lane && b==w.meta->callback) {
            auto *p=text(w.out)+w.reach[b].base;
            p[3]=0xf90007e0; // str x0,[sp,#8]  closure environment
            p[4]=0xf9000be1; // str x1,[sp,#16] output
        }
    }
};
using Schedule=token::Pipeline<IteratorBackend>;
} // namespace iterator_backend

#ifndef LEXER_LIBRARY
int main(int argc, char **argv) { return native::run<iterator_backend::Schedule,true>(argc,argv); }
#endif
#endif
