#pragma once
#include <cstdlib>

namespace cold {
// Zero selects the original offsets. A smaller positive ceiling exercises
// the same on-device overflow check as a dense source file.
inline U packing_limit() {
    auto flag = std::getenv("GPU_COLD_PACK");
    auto limit = std::getenv("GPU_COLD_OP_LIMIT");
    if (!flag && !limit)
        return 0;
    if (!flag || strcmp(flag, "1"))
        fail("compact scratch requires GPU_COLD_PACK=1");
    if (!limit)
        return ~0u;
    U value = 0;
    for (; *limit; ++limit) {
        if (*limit < '0' || *limit > '9' || value > 6553)
            fail("expected GPU_COLD_OP_LIMIT from 1 to 65536");
        value = value * 10 + (*limit - '0');
    }
    if (!value || value > 65536)
        fail("expected GPU_COLD_OP_LIMIT from 1 to 65536");
    return value;
}

// Reserve the same bounded address range for each stream. The byte-derived
// scratch layout stays on the device. Demand paging can avoid backing holes
// between live ranges without asking the GPU for intermediate counts.
struct Storage {
    const char *policy = std::getenv("GPU_COLD_ARENA");
    int64_t context_us = 0, allocation_start = 0;
    size_t before = 0, total = 0;

    Storage() {
        if (!policy)
            return;
        if (strcmp(policy, "device") && strcmp(policy, "managed") && strcmp(policy, "pageable"))
            fail("expected GPU_COLD_ARENA=device|managed|pageable");
        auto start = ipc::now();
        CUDA(cudaFree(nullptr));
        context_us = ipc::now() - start;
        if (strcmp(policy, "device")) {
            int concurrent;
            CUDA(cudaDeviceGetAttribute(&concurrent, cudaDevAttrConcurrentManagedAccess, 0));
            if (!concurrent)
                fail("cold arena requires concurrent managed access");
        }
        if (pageable()) {
            int supported;
            CUDA(cudaDeviceGetAttribute(&supported, cudaDevAttrPageableMemoryAccess, 0));
            if (!supported)
                fail("cold arena requires pageable memory access");
        }
        CUDA(cudaMemGetInfo(&before, &total));
        allocation_start = ipc::now();
    }

    bool pageable() const { return policy && !strcmp(policy, "pageable"); }

    unsigned char *reserve(size_t bytes) const {
        unsigned char *p;
        if (pageable()) {
            p = static_cast<unsigned char *>(std::aligned_alloc(256, bytes));
            if (!p)
                fail("pageable arena allocation failed");
        } else if (policy && !strcmp(policy, "managed")) {
            CUDA(cudaMallocManaged(&p, bytes));
        } else {
            CUDA(cudaMalloc(&p, bytes));
        }
        return p;
    }

    // Global device snapshots, including other processes. These are neither
    // per-process usage nor peaks. The ready line reports logical capacity.
    void ready() const {
        if (!policy)
            return;
        auto elapsed = ipc::now() - allocation_start;
        size_t available, capacity;
        CUDA(cudaMemGetInfo(&available, &capacity));
        printf("arena policy=%s context_us=%lld allocation_us=%lld free_before=%zu "
               "free_ready=%zu total=%zu\n", policy, (long long)context_us,
               (long long)elapsed, before, available, total);
    }
    void drained() const {
        if (!policy)
            return;
        size_t available, capacity;
        CUDA(cudaMemGetInfo(&available, &capacity));
        printf("drained free_after=%zu\n", available);
    }
};
} // namespace cold
