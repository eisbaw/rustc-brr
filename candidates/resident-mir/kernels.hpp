#pragma once
// The y dimension selects the crate. Single requests always use slot zero.
#include "../unit-parallel/warps.hpp"

__global__ void discover(Program p, Arena *a) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    specialize(p, a->graph);
}

__global__ void compile_instances(Program p, Arena *a, U *scratch, Capacity cap, UnitSchedule schedule) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    U id = blockIdx.x, pc = threadIdx.x;
    if (id >= a->graph.count) return;
    auto key = a->graph.keys[id];
    const Def &d = p.def(key.def);
    if (schedule.warp && d.count <= WarpOps) return;
    __shared__ Body b;
    __shared__ Optimizer opt;
    if (pc < d.locals) b.types[pc] = subst(p.words[d.types + pc], key);
    if (pc < d.count) prepare(p, a->graph, id, b, pc);

    // Monotone dataflow from empty live sets. Read one generation and
    // publish the next together, including back edges and call continuations.
    __shared__ U live[MaxOps];
    live[pc] = 0;
    __syncthreads();
    U passes = 0;
    for (;;) {
        U next = 0;
        if (pc < d.count) {
            const auto &s = b.ins[pc];
            next = transfer(s, live_out(s, pc, live));
        }
        bool changed = next != live[pc];
        __syncthreads();
        live[pc] = next;
        ++passes;
        if (!__syncthreads_or(changed)) break;
    }
    b.live[pc] = live[pc];
    __syncthreads();
    __shared__ U rows[MaxLocals];
    if (pc < 32)
        finish_warp(p, *a, id, d, b, Code(scratch, cap, blockIdx.y * cap.instances + id),
                    opt, passes, schedule, rows);
}

__global__ void plan_elf(Program p, Arena *a) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    if (!threadIdx.x) prune(p, *a);
    __syncthreads();
    Totals t = prefix(*a);
    if (!threadIdx.x) layout(p, *a, t);
}

__global__ void write_elf(Program p, Arena *a, U *scratch, Capacity cap) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    U id = blockIdx.x * blockDim.x + threadIdx.x;
    if (id < a->graph.count)
        scatter(p, *a, Code(scratch, cap, blockIdx.y * cap.instances + id), id);
}

inline void launch_instances(Program p, Arena *arena, U *scratch, Capacity cap,
                             UnitSchedule schedule, U n, cudaStream_t stream = nullptr) {
    bool warp = schedule.warp;
    if (warp) {
        U blocks = (cap.instances + WarpsPerBlock - 1) / WarpsPerBlock;
        compile_warps<<<dim3(blocks,n),32 * WarpsPerBlock,0,stream>>>(p, arena, scratch, cap, schedule);
    }
    if (!warp || cap.ops > WarpOps)
        compile_instances<<<dim3(cap.instances,n),MaxOps,0,stream>>>(p, arena, scratch, cap, schedule);
}

inline cudaError_t launch_pipeline(Program p, Arena *arena, U *scratch, Capacity cap,
                                   UnitSchedule schedule, U n = 1, cudaStream_t stream = nullptr) {
    discover<<<dim3(1,n),ScanWidth,0,stream>>>(p, arena);
    launch_instances(p, arena, scratch, cap, schedule, n, stream);
    plan_elf<<<dim3(1,n),ScanWidth,0,stream>>>(p, arena);
    write_elf<<<dim3((cap.instances + 127) / 128,n),128,0,stream>>>(p, arena, scratch, cap);
    return cudaGetLastError();
}

// A batch has fixed pitches but transfers only as far as the largest object.
inline cudaError_t download(Result *out, Arena *arena, U n = 1) {
    cudaError_t status = cudaMemcpy2D(out, sizeof(Result), &arena->out, sizeof(Arena),
                                      HeaderBytes, n, cudaMemcpyDeviceToHost);
    if (status != cudaSuccess) return status;
    U bytes = 0;
    for (U i = 0; i < n; ++i) {
        if (out[i].size > ObjectLimit) return cudaErrorInvalidValue;
        if (bytes < out[i].size) bytes = out[i].size;
    }
    if (!bytes) return cudaSuccess;
    return cudaMemcpy2D(out->bytes, sizeof(Result), arena->out.bytes, sizeof(Arena),
                        bytes, n, cudaMemcpyDeviceToHost);
}
