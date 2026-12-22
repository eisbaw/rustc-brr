#pragma once
#include <condition_variable>

// One block per ready SRC4 module. Reuse its original slot's device pointers,
// including its error status, for the entire resolution and lowering pass.
namespace grouped {
constexpr U Width = 4;
struct Module {
    const U *raw;
    source::Token *tokens;
    bundle::Catalog *catalog;
    U *input;
    hir::Status *error;
};
struct Batch {
    Module modules[Width];
};
__global__ void groupModules(Batch batch) {
    auto m = batch.modules[blockIdx.x];
    if (!threadIdx.x)
        bundle::resolve_one(reinterpret_cast<const char *>(m.raw + 14), m.tokens, m.catalog, m.error);
    __syncthreads();
    bundle::lower_one(m.raw, m.tokens, m.catalog, m.input, m.error, threadIdx.x);
}

inline unsigned delay() {
    const char *s = getenv("GPU_GRAPH_GROUP_US");
    if (!s)
        return 0;
    char *end;
    auto us = strtoul(s, &end, 10);
    if (!us || us > 10000 || *end)
        fail("expected GPU_GRAPH_GROUP_US=1..10000");
    return us;
}

struct Participant {
    Module module;
    cudaStream_t stream;
    cudaEvent_t event;
    Wide nonce;
    int64_t arrived;
    bool submitted = false;
};

// Only the first arrival submits a grid. The lock protects the host launch
// list, never the running kernels. A bounded deadline handles a lone module.
inline void enqueue(Arena &arena, Module module, Wide nonce, unsigned us) {
    static std::mutex gate;
    static std::condition_variable changed;
    static Participant *queue[Width];
    static unsigned count = 0;
    Participant mine{module, arena.stream, arena.ev[7], nonce, ipc::now()};
    CUDA(cudaEventRecord(mine.event, mine.stream));
    std::unique_lock lock(gate);
    if (count == Width)
        changed.wait(lock, [] { return count < Width; });
    queue[count++] = &mine;
    if (count != 1) {
        if (count == Width)
            changed.notify_all();
        changed.wait(lock, [&] { return mine.submitted; });
        return;
    }
    changed.wait_for(lock, std::chrono::microseconds(us), [] { return count == Width; });
    Batch work{};
    auto start = ipc::now();
    for (U i = 0; i < count; i++) {
        const auto &p = *queue[i];
        work.modules[i] = p.module;
        if (i)
            CUDA(cudaStreamWaitEvent(mine.stream, p.event, 0));
    }
    groupModules<<<count, 32, 0, mine.stream>>>(work);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(mine.event, mine.stream));
    for (U i = 0; i < count; i++) {
        auto &p = *queue[i];
        if (i)
            CUDA(cudaStreamWaitEvent(p.stream, mine.event, 0));
        p.submitted = true;
        printf("batch leader=%llu nonce=%llu index=%u size=%u wait_us=%lld\n", (unsigned long long)nonce,
               (unsigned long long)p.nonce, i, count, (long long)(start - p.arrived));
        queue[i] = nullptr;
    }
    count = 0;
    changed.notify_all();
}
} // namespace grouped
