#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <vector>
#include <cuda_runtime.h>
#include "kernels.hpp"

#define CUDA(expr) do { cudaError_t e = (expr); if (e != cudaSuccess) { \
    fprintf(stderr, "GPU %s: %s\n", #expr, cudaGetErrorString(e)); return 1; } } while (0)

int main() {
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    const char *cleanup = std::getenv("GPU_CLEANUP");
    bool sync = cleanup && !std::strcmp(cleanup, "sync-reset");
    if (cleanup && !sync && std::strcmp(cleanup, "reset")) {
        fprintf(stderr, "GPU_CLEANUP must be reset, sync-reset or unset\n");
        return 1;
    }
    std::vector<U> words;
    if (!read_request(words)) {
        fprintf(stderr, "GPU unsupported or malformed GPU5 request\n");
        return 1;
    }
    size_t bytes = words.size() * sizeof(U);
    Capacity cap;
    cap.include(words.data());
    UnitSchedule schedule;
    if (!unit_schedule(schedule)) return 1;
    U *device;
    Arena *arena;
    U *scratch;
    CUDA(cudaMalloc(&scratch, cap.bytes()));
    CUDA(cudaMalloc(&device, bytes));
    CUDA(cudaMalloc(&arena, sizeof(Arena)));
    CUDA(cudaMemcpy(device, words.data(), bytes, cudaMemcpyHostToDevice));
    auto ready = Clock::now();
    CUDA(launch_pipeline({device}, arena, scratch, cap, schedule));
    auto launched = Clock::now();
    std::unique_ptr<Result> storage(new Result);
    Result &out = *storage;
    CUDA(download(&out, arena));
    auto done = Clock::now();
    if (sync) CUDA(cudaDeviceSynchronize());
    auto synced = Clock::now();
    CUDA(cudaFree(scratch));
    CUDA(cudaFree(arena));
    CUDA(cudaFree(device));
    auto freed = Clock::now();
    if (cleanup) CUDA(cudaDeviceReset());
    auto released = Clock::now();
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
    if (fwrite(out.bytes, 1, out.size, stdout) != out.size || fflush(stdout)) return 1;
    // On GX10 steady_clock and the replay parent's monotonic clock share CLOCK_MONOTONIC.
    auto flushed = Clock::now();
    fprintf(stderr, "GPU cleanup=%s sync_us=%.1f free_us=%.1f reset_us=%.1f output_us=%.1f flushed_ns=%lld\n",
            cleanup ? cleanup : "default", sync ? us(synced-done) : 0.0, us(freed-synced),
            cleanup ? us(released-freed) : 0.0, us(flushed-released),
            static_cast<long long>(std::chrono::duration_cast<std::chrono::nanoseconds>(
                flushed.time_since_epoch()).count()));
    return 0;
}
