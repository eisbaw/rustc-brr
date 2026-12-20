#include <chrono>
#include <cstdio>
#include <vector>
#include <cuda_runtime.h>
#include "object.hpp"

__global__ void discover(Program p, Arena *a) {
    specialize(p, a->graph);
}

__global__ void compile_instances(Program p, Arena *a) {
    U id = blockIdx.x, pc = threadIdx.x;
    if (id >= a->graph.count) return;
    auto key = a->graph.keys[id];
    const Def &d = p.def(key.def);
    Body &b = a->bodies[id];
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
    if (pc == 0) {
        b.passes = passes;
        allocate(d, b);
        if (!select(d, b, a->code[id])) a->errors[id] = 1;
    }
}

__global__ void emit_elf(Program p, Arena *a) {
    object(p, *a);
}

#define CUDA(expr) do { cudaError_t e = (expr); if (e != cudaSuccess) { \
    fprintf(stderr, "GPU %s: %s\n", #expr, cudaGetErrorString(e)); return 1; } } while (0)

int main() {
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    std::vector<U> words(MaxWords);
    size_t bytes = fread(words.data(), 1, words.size() * sizeof(U), stdin);
    if (bytes % sizeof(U) || fgetc(stdin) != EOF || ferror(stdin)
        || !valid(words.data(), bytes / sizeof(U))) {
        fprintf(stderr, "GPU unsupported or malformed GPU1 request\n");
        return 1;
    }
    U *device;
    Arena *arena;
    CUDA(cudaMalloc(&device, bytes));
    CUDA(cudaMalloc(&arena, sizeof(Arena)));
    CUDA(cudaMemset(arena, 0, sizeof(Arena)));
    CUDA(cudaMemcpy(device, words.data(), bytes, cudaMemcpyHostToDevice));
    auto ready = Clock::now();
    discover<<<1,1>>>({device}, arena);
    CUDA(cudaGetLastError());
    compile_instances<<<MaxInstances,MaxOps>>>({device}, arena);
    CUDA(cudaGetLastError());
    emit_elf<<<1,1>>>({device}, arena);
    CUDA(cudaGetLastError());
    auto launched = Clock::now();
    std::vector<Result> storage(1);
    Result &out = storage.front();
    CUDA(cudaMemcpy(&out, &arena->out, sizeof(out), cudaMemcpyDeviceToHost));
    auto done = Clock::now();
    CUDA(cudaFree(arena));
    CUDA(cudaFree(device));
    if (out.error || !out.size || out.size > ObjectLimit) {
        fprintf(stderr, "GPU code capacity error=%u object=%u\n", out.error, out.size);
        return 1;
    }
    auto us = [](auto dt) { return std::chrono::duration<double, std::micro>(dt).count(); };
    fprintf(stderr, "GPU upload=%zu download=%zu allocated=%zu setup_us=%.1f launch_us=%.1f "
            "wait_us=%.1f instances=%u instructions=%u folds=%u dead=%u passes=%u spills=%u\n",
            bytes, sizeof(out), sizeof(Arena) + bytes, us(ready-start), us(launched-ready),
            us(done-launched), out.instances, out.instructions, out.folded, out.eliminated,
            out.iterations, out.spills);
    return fwrite(out.bytes, 1, out.size, stdout) == out.size && fflush(stdout) == 0 ? 0 : 1;
}
