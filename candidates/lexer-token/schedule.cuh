#pragma once
#include "object.cuh"
#include "../lexer-parallel/layout.cuh"

namespace token {
static U readWord(const char *s) {
    check(*s && std::strspn(s,"0123456789")==std::strlen(s),"invalid XID stable ID");
    auto value=std::strtoull(s,nullptr,10);
    check(value<=UINT32_MAX,"XID stable ID word overflow");
    return U(value);
}

static Delivery readDelivery() {
    auto nonce=std::getenv("LEXER_NONCE");
    auto low=std::getenv("LEXER_XID_LOW");
    auto high=std::getenv("LEXER_XID_HIGH");
    auto svh=std::getenv("LEXER_XID_SVH");
    if (!nonce && !low && !high && !svh)
        return {1160351160u,4219602195u,
            "Svh { hash: Fingerprint(13287745078597032779, 14317768661448323278) }",{}};
    check(nonce && low && high && svh,"incomplete lexer delivery parameters");
    check(std::strlen(nonce)==32 && std::strspn(nonce,"0123456789abcdef")==32,
          "expected 32 lowercase hex digits for lexer nonce");
    Delivery pin{readWord(low),readWord(high),{},"gpu_first_token_"};
    check(*svh && std::strlen(svh)<sizeof(pin.svh),"invalid XID hash length");
    std::strcpy(pin.svh,svh);
    std::strcat(pin.entry,nonce);
    return pin;
}

template<class Backend>
MIR_HD inline void selectInstruction(Context w, U pc) {
    if (w.seen[pc]) {
        U b=w.seen[pc]-1;
        if (w.plan->live[b]) Backend::lower(w,b,pc);
    }
}

#ifdef __CUDACC__
__global__ void collect(Context w) {
    parallel::gather(w,blockIdx.x,threadIdx.x,parallel::Warp);
}
template<class Backend> __global__ void requests(Context w, bool all, bool missing, Delivery pin) {
    Backend::discover(w,all,missing,pin);
}
template<class Backend> __global__ void select(Context w) {
    U pc=blockIdx.x*blockDim.x+threadIdx.x;
    if (pc<w.m.slots && !w.out->error) selectInstruction<Backend>(w,pc);
}
template<class Backend> __global__ void linkObject(Context w, Delivery pin) { Backend::link(w,pin); }
template<class Backend> __global__ void encode(Context w) {
    if (!w.out->error && w.plan->live[blockIdx.x]) Backend::encode(w,blockIdx.x,threadIdx.x);
}
#endif

struct KeepFragments {
    static void run(Context) {}
};

template<class Backend,class PostSelection=KeepFragments,U RequestThreads=1> struct Pipeline {
    Delivery delivery=readDelivery();
    Arena<parallel::Index> index;
    Arena<parallel::Uses> uses;
    Arena<Metadata> meta;
    explicit Pipeline(Work w) : index(w.q.l.bodies), uses(w.q.l.nodes) {}
    static size_t extraBytes(Layout l) {
        return sizeof(parallel::Index)*l.bodies + sizeof(parallel::Uses)*l.nodes + sizeof(Metadata);
    }
    void visitBody(Work,U) {} // Pack after all adjustments are present.
    void execute(Work work, bool all, bool missing) {
        Context w{{work,index.ptr,uses.ptr},meta.ptr};
        U bodies=w.q.l.bodies;
        uses.clear(w.q.l.nodes);
        meta.clear();
#ifdef __CUDACC__
        parallel::visit<<<bodies,parallel::Threads>>>(work);
        collect<<<bodies,parallel::Warp>>>(w);
        requests<Backend><<<1,RequestThreads>>>(w,all,missing,delivery);
        select<Backend><<<(w.m.slots+127)/128,128>>>(w);
        PostSelection::run(w);
        parallel::sizeBodies<<<bodies,parallel::Threads>>>(work);
        linkObject<Backend><<<1,1>>>(w,delivery);
        encode<Backend><<<bodies,Lanes>>>(w);
#else
        for (U b=0; b<bodies; ++b) parallel::visit(work,b);
        for (U b=0; b<bodies; ++b) parallel::gather(w,b,0,1);
        Backend::discover(w,all,missing,delivery);
        if (w.out->error) return;
        for (U pc=1; pc<w.m.slots; ++pc) selectInstruction<Backend>(w,pc);
        PostSelection::run(w);
        for (U b=0; b<bodies; ++b) if (w.plan->live[b]) parallel::sizeBodies(work,b);
        Backend::link(w,delivery);
        if (!w.out->error)
            for (U b=0; b<bodies; ++b) if (w.plan->live[b])
                for (U lane=0; lane<Lanes; ++lane) Backend::encode(w,b,lane);
#endif
    }
};
} // namespace token
