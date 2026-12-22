#include "blocks.cuh"
#include "layout.cuh"
#ifdef GPU_PARAM_ATTRS
#include "../lexer-attributes/usage.cuh"
#endif

namespace runtime_mir {
struct Runtime : Builder {
    MIR_HD void blocks(U b,U lane,U stride) const {
        auto &g=bodies[b];
        if (w.out->error || !rows[b].kind || g.error) return;
        auto &r=w.reach[b];
        bool scalar=rows[b].kind==instances::Scalar;
        for (U i=lane;i<r.count;i+=stride) {
            U pc=r.pcs[i];
            auto &x=w.m.code[pc];
            auto &f=w.fragments[pc];
            f.count=f.failure=0;
            Buffer buf{reinterpret_cast<instances::Byte*>(f.words),0,sizeof(f.words)};
            if (scalar) {
                if (x.op==Literal && x.site==w.q.body(b).value) {
                    buf.put(x.type); buf.put(x.a); buf.put(x.b);
                } else if (x.op!=Return && x.op!=Jump) f.failure=423;
                f.count=buf.size;
            } else if (slots[pc].block) {
                Block process{*this,b,pc,x,slots[pc],g,w.q,buf,0};
                process.emit();
                f.count=process.out.size;
                f.failure=process.error;
            }
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
#if defined(GPU_WARP_PUBLISH) && defined(__CUDA_ARCH__)
        if (lane<32) indexFragments(b,lane);
#else
        if (!lane) {
            U bytes=g.header;
            for (U i=0;i<r.count;++i) {
                auto &f=w.fragments[r.pcs[i]];
                if (f.failure || f.count>sizeof(f.words)) {
                    g.fail(f.failure ? f.failure : 424,w.m.code[r.pcs[i]].site); return;
                }
                f.offset=bytes;
                bytes+=f.count;
            }
            if (!bytes) g.fail(425,w.q.body(b).item);
            rows[b].bytes=bytes;
        }
#endif
    }
#ifdef GPU_WARP_PUBLISH
#include "../lexer-warp-publish/offsets.cuh"
#endif
    MIR_HD void encode(U b,U lane,U stride) const {
        if (w.out->error || !rows[b].kind) return;
        if (!lane && bodies[b].header) {
            Buffer out{w.out->object+rows[b].offset,0,bodies[b].header};
            bodies[b].prefix(out);
        }
        deliver(b,lane,stride);
    }
};

#ifdef __CUDACC__
#ifdef GPU_WARP_PUBLISH
__global__ void runtimeLocals(Runtime e);
#else
__global__ void runtimeLocals(Runtime e) { e.declare(blockIdx.x); }
#endif
#ifdef GPU_INLINE_MIR
__global__ void runtimeInline(Runtime e) { e.inlineCleanup(blockIdx.x,threadIdx.x,blockDim.x); }
#endif
__global__ void runtimeBlocks(Runtime e) { e.blocks(blockIdx.x,threadIdx.x,blockDim.x); }
__global__ void runtimeLayout(Runtime e) {
    __shared__ Scratch temp;
    LayoutPass{e,temp,threadIdx.x,blockDim.x}.run();
}
__global__ void runtimeEncode(Runtime e) { e.encode(blockIdx.x,threadIdx.x,blockDim.x); }
__global__ void runtimeSeal(Runtime e) { e.receipt(threadIdx.x); }
#endif
struct Schedule : instances::Base {
    Arena<instances::Row> rows;
    Arena<BodyMap> bodies;
    Arena<Slot> slots;
    explicit Schedule(Work w): instances::Base(w),rows(w.q.l.bodies),bodies(w.q.l.bodies),slots(w.m.slots) {}
    static size_t extraBytes(Layout l) {
        return instances::Base::extraBytes(l)+(sizeof(instances::Row)+sizeof(BodyMap))*l.bodies+
            sizeof(Slot)*(begin(l.nodes+l.bodies)+l.adjustments);
    }
    void execute(Work w,bool all,bool missing) {
        instances::Base::execute(w,all,missing);
        slots.clear(w.m.slots);
        Runtime e{{{w,rows.ptr,code.ptr,scratch.ptr},bodies.ptr,slots.ptr}};
#ifdef GPU_SWITCH_INLINE_MIR
        e.direct=std::getenv("RUSTC_GPU_INLINE_MIR")!=nullptr;
#endif
        U n=w.q.l.bodies;
#ifdef __CUDACC__
#ifdef GPU_WARP_PUBLISH
        runtimeLocals<<<n,32>>>(e);
#else
        runtimeLocals<<<n,1>>>(e);
#endif
#ifdef GPU_INLINE_MIR
        if (e.direct) runtimeInline<<<n,128>>>(e);
#endif
        runtimeBlocks<<<n,128>>>(e);
#ifdef GPU_PARAM_ATTRS
#ifdef GPU_WARP_PUBLISH
        runtimeAttributes<<<n,128>>>(e);
#else
        runtimeAttributes<<<n,32>>>(e);
#endif
#endif
        runtimeLayout<<<1,LayoutLanes>>>(e);
        runtimeEncode<<<n,128>>>(e);
        runtimeSeal<<<1,32>>>(e);
#else
        for (U b=0;b<n;++b) e.declare(b);
#ifdef GPU_INLINE_MIR
        if (e.direct) for (U b=0;b<n;++b) e.inlineCleanup(b,0,1);
#endif
        for (U b=0;b<n;++b) e.blocks(b,0,1);
#ifdef GPU_PARAM_ATTRS
        auto started=Clock::now();
        for (U b=0;b<n;++b) Usage{e,b,w.q.body(b)}.run(0,1);
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-started);
        fprintf(stderr,"attributes_ns=%lld\n",static_cast<long long>(ns.count()));
#endif
        Scratch temp;
        LayoutPass{e,temp,0,1}.run();
        for (U b=0;b<n;++b) e.encode(b,0,1);
        for (U j=0;j<32;++j) e.receipt(j);
#endif
    }
};
} // namespace runtime_mir
#ifndef LEXER_RUNTIME_MIR_LIBRARY
struct Entry : lexer_resolved::Profile { using Backend=runtime_mir::Schedule; };
#include "../lexer-library/main.cuh"
#endif
