#include <chrono>
#include <cstdio>
#include <memory>
#include <vector>
#include <cuda_runtime.h>
#include "kernels.hpp"

#define CUDA(expr) do { cudaError_t e = (expr); if (e != cudaSuccess) { \
    fprintf(stderr, "GPU %s: %s\n", #expr, cudaGetErrorString(e)); return 1; } } while (0)

int main() {
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    std::vector<U> words;
    if (!read_request(words)) {
        fprintf(stderr, "GPU unsupported or malformed GPU2 request\n");
        return 1;
    }
    size_t bytes = words.size() * sizeof(U);
    Capacity cap;
    cap.include(words.data());
    U *device;
    Arena *arena;
    U *scratch;
    CUDA(cudaMalloc(&scratch, cap.bytes()));
    CUDA(cudaMalloc(&device, bytes));
    CUDA(cudaMalloc(&arena, sizeof(Arena)));
    CUDA(cudaMemcpy(device, words.data(), bytes, cudaMemcpyHostToDevice));
    auto ready = Clock::now();
    CUDA(launch_pipeline({device}, arena, scratch, cap));
    auto launched = Clock::now();
    std::unique_ptr<Result> storage(new Result);
    Result &out = *storage;
    CUDA(download(&out, arena));
    auto done = Clock::now();
    CUDA(cudaFree(scratch));
    CUDA(cudaFree(arena));
    CUDA(cudaFree(device));
    if (out.error || !out.size || out.size > ObjectLimit) {
        fprintf(stderr, "GPU code capacity error=%u object=%u\n", out.error, out.size);
        return 1;
    }
    auto us = [](auto dt) { return std::chrono::duration<double, std::micro>(dt).count(); };
    fprintf(stderr, "GPU upload=%zu download=%zu allocated=%zu setup_us=%.1f launch_us=%.1f "
            "wait_us=%.1f instances=%u instructions=%u folds=%u dead=%u passes=%u spills=%u\n",
            bytes, size_t(HeaderBytes + out.size), sizeof(Arena) + bytes + cap.bytes(), us(ready-start), us(launched-ready),
            us(done-launched), out.instances, out.instructions, out.folded, out.eliminated,
            out.iterations, out.spills);
    return fwrite(out.bytes, 1, out.size, stdout) == out.size && fflush(stdout) == 0 ? 0 : 1;
}
