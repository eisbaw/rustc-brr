#include <chrono>
#include <cstdio>
#include <vector>
#include <cuda_runtime.h>
#include "kernels.hpp"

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
