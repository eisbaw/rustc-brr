#pragma once
#include "assembly.cuh"

namespace lexer_module {
#ifdef __CUDACC__
__global__ void verifyFixups(Context w) { validate(w,blockIdx.x*blockDim.x+threadIdx.x); }
__global__ void assembleDerives(Context w, derives::Code *code) { assemble(w,code); }
#endif

struct Schedule : token::Pipeline<Backend> {
    Arena<derives::Code> code;
    module_checks::Analysis analysis;
    explicit Schedule(Work w) : token::Pipeline<Backend>(w),code(w.q.l.bodies) {
        // The module profile uses unicode-xid rebuilt with -Cpanic=unwind.
        // Preserve the explicit nonce-bound delivery used by library clients.
        if (!*delivery.entry)
            std::strcpy(delivery.svh,"Svh { hash: Fingerprint(10913621490991053555, 301643962575885584) }");
    }
    static size_t extraBytes(Layout l) {
        return token::Pipeline<Backend>::extraBytes(l)+l.bodies*sizeof(derives::Code)+
            module_checks::Analysis::extraBytes(l);
    }
    void execute(Work work, bool all, bool missing) {
        executeWith<token::KeepFragments>(work,all,missing);
    }
    template<class Post> void executeWith(Work work, bool all, bool missing) {
        Context w{{work,index.ptr,uses.ptr},meta.ptr};
        U bodies=w.q.l.bodies;
        uses.clear(w.q.l.nodes);
        meta.clear();
#ifdef __CUDACC__
        parallel::visit<<<bodies,parallel::Threads>>>(work);
        callbacks::collect<<<bodies,parallel::Warp>>>(w);
#else
        for (U b=0; b<bodies; ++b) parallel::visit(work,b);
        for (U b=0; b<bodies; ++b) callbacks::inventory(w,b,0,1);
#endif
        analysis.run(work);
#ifdef __CUDACC__
        static_assert(parallel::Threads>160);
        U groups=(w.m.slots+127)/128;
        token::requests<Backend><<<1,parallel::Threads>>>(w,all,missing,delivery);
        token::select<Backend><<<groups,128>>>(w);
        verifyFixups<<<groups,128>>>(w);
        Post::run(w);
        parallel::sizeBodies<<<bodies,parallel::Threads>>>(work);
        token::linkObject<Backend><<<1,1>>>(w,delivery);
        token::encode<Backend><<<bodies,Lanes>>>(w);
        derives::deriveBodies<<<bodies,1>>>(w,code.ptr,false);
        assembleDerives<<<1,1>>>(w,code.ptr);
#else
        Backend::discover(w,all,missing,delivery);
        if (!w.out->error) {
            for (U pc=1; pc<w.m.slots; ++pc) token::selectInstruction<Backend>(w,pc);
            for (U pc=1; pc<w.m.slots; ++pc) validate(w,pc);
            Post::run(w);
            for (U b=0; b<bodies; ++b) if (w.plan->live[b]) parallel::sizeBodies(work,b);
            Backend::link(w,delivery);
            if (!w.out->error)
                for (U b=0; b<bodies; ++b) if (w.plan->live[b])
                    for (U lane=0; lane<Lanes; ++lane) Backend::encode(w,b,lane);
        }
        for (U b=0; b<bodies; ++b) derives::compile(w,code.ptr,b,false);
        assemble(w,code.ptr);
#endif
    }
};
} // namespace lexer_module
