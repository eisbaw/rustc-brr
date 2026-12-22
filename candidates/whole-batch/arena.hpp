#pragma once
#include "ipc.hpp"
#include "../cold-executable/memory.hpp"

// Nonblocking stream per slot. Never resize while the service is live.
// A direct one-off invocation instead owns exact-sized allocations.
struct Arena {
    cudaStream_t stream{};
    cudaEvent_t ev[8]{};
    unsigned char *base = nullptr, *reply = nullptr, *mapped = nullptr;
    U *staging = nullptr;
    size_t cursor = 0, limit = 0;
    std::vector<void *> owned;
    bool pageable = false;

    explicit Arena(size_t bytes = 0, const cold::Storage *storage = nullptr) : limit(bytes) {
        CUDA(cudaStreamCreateWithFlags(&stream, cudaStreamNonBlocking));
        for (auto &e : ev)
            CUDA(cudaEventCreate(&e));
        if (bytes) {
            if (storage) {
                base = storage->reserve(bytes);
                pageable = storage->pageable();
            } else {
                CUDA(cudaMalloc(&base, bytes));
            }
            CUDA(cudaMallocHost(&staging, ipc::Limit));
            map(ipc::Limit + 256);
        }
    }
    Arena(const Arena &) = delete;
    static void ready(int n, const char *mode, size_t bytes) {
        printf("ready slots=%d mode=%s device=%zu pinned=%zu\n", n, mode, n * bytes,
               size_t(n) * (2 * ipc::Limit + 256));
    }
    void activate() { CUDA(cudaSetDevice(0)); }
    void drain() { CUDA(cudaStreamSynchronize(stream)); }
    void poison() {
        CUDA(cudaMemsetAsync(base, 0xa5, limit, stream));
        drain();
        memset(reply, 0x55, ipc::Limit + 256);
    }

    void map(size_t bytes) {
        CUDA(cudaHostAlloc(&reply, bytes, cudaHostAllocMapped));
        CUDA(cudaHostGetDevicePointer(&mapped, reply, 0));
    }
    template <class T> T *device(size_t count) {
        if (count > SIZE_MAX / sizeof(T))
            fail("whole arena size overflow");
        size_t bytes = count * sizeof(T);
        if (!base) {
            T *p;
            CUDA(cudaMalloc(&p, bytes));
            owned.push_back(p);
            return p;
        }
        size_t offset = (cursor + 255) & ~size_t(255);
        if (offset > limit || bytes > limit - offset)
            fail("whole service arena exhausted");
        cursor = offset + bytes;
        return reinterpret_cast<T *>(base + offset);
    }
    ~Arena() {
        for (auto p : owned)
            CUDA(cudaFree(p));
        if (pageable)
            std::free(base);
        else if (base)
            CUDA(cudaFree(base));
        if (staging)
            CUDA(cudaFreeHost(staging));
        if (reply)
            CUDA(cudaFreeHost(reply));
        for (auto e : ev)
            CUDA(cudaEventDestroy(e));
        CUDA(cudaStreamDestroy(stream));
    }
};
