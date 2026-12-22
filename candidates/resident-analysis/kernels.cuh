#pragma once
#include <cuda_runtime.h>
#include "native.cuh"
#include "../parallel-object/layout.cuh"
#include "../typed-analysis/flow.cuh"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <vector>

#define CUDA(call)                                                                                           \
    do {                                                                                                     \
        cudaError_t e = (call);                                                                              \
        if (e != cudaSuccess) {                                                                              \
            fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(e));                                       \
            exit(1);                                                                                         \
        }                                                                                                    \
    } while (0)
using Clock = std::chrono::steady_clock;
double elapsed(Clock::time_point t) {
    return std::chrono::duration<double, std::micro>(Clock::now() - t).count();
}

struct Interval {
    unsigned long long start, stop;
};
__device__ unsigned long long stamp() {
    unsigned long long t;
    asm volatile("mov.u64 %0, %%globaltimer;" : "=l"(t));
    return t;
}

__global__ void infer(Image q, U *types, Point *points) {
    if (Typed)
        flow(q, points, types, blockIdx.x, threadIdx.x, blockDim.x);
    else
        infer_owner(q, blockIdx.x, types, threadIdx.x, blockDim.x);
}

__global__ void lower(Image q, Result *r, Binding *locals, Interval *time) {
    U j = blockIdx.x;
    if (threadIdx.x)
        return;
    if (time)
        time[j].start = stamp();
    analyze(q, j, r[j], locals + j * MaxBindings);
    if (time)
        time[j].stop = stamp();
}
__global__ void check(Result *r, U *conflicts) {
    U j = blockIdx.x;
    for (U k = threadIdx.x + 1; k <= r[j].count; k += blockDim.x)
        conflicts[j * MaxOps + k] = check_loan(r[j], k);
}
__global__ void layout(Image q, Result *r, const U *conflicts, Output *out) {
    plan(q, r, conflicts, *out);
}
__global__ void encode(Image q, const Result *r, Output *out) {
    U j = blockIdx.x;
    for (U k = threadIdx.x; k <= r[j].count; k += blockDim.x)
        select_op(q, j, r[j], k, *out);
}

// A single mapped publication after all checks. No round trip to size the ELF.
__global__ void publish(Output *object, Output *reply) {
    U i = blockDim.x * blockIdx.x + threadIdx.x;
    if (!i) {
        reply->size = object->size;
        reply->bad = object->bad;
    }
    for (; i < object->size; i += blockDim.x * gridDim.x)
        reply->elf.bytes()[i] = object->elf.bytes()[i];
}

// Trusted fork output. Bound reads even on accidental truncation or bad indices.
bool valid(Image q, size_t len, U magic = Typed ? 0x334e4951 : 0x324e4951) {
    auto h = q.p;
    if (len < 44 || h[0] != magic || !h[1] || !h[2] || !h[3] || !h[4] ||
        h[4] > ObjectCapacity || h[10] > ObjectCapacity ||
        !h[7] || len > 16 * 1024 * 1024 ||
        len != 44 + 28ull * h[10] + 20ull * (uint64_t(h[1]) + h[2]) + (84ull + (Typed ? sizeof(HostType) : 0)) * h[3] + 28ull * h[4] +
                   12ull * (uint64_t(h[5]) + h[6]) + 16ull * h[8] + 4ull * h[9] + h[7])
        return false;
    if (*q.text(h[7] - 1))
        return false;
    auto owners = h + 11 + 5 * h[1];
    for (U j = 0; j < h[10]; ++j)
        if (q.imports()[j].symbol >= h[7])
            return false;
    for (U j = 0; j < h[5]; ++j) {
        auto arg = q.arguments() + 3 * j;
        if (arg[0] >= h[3] || arg[1] >= h[3])
            return false;
    }
    U next = 0;
    for (U j = 0; j < h[2]; ++j) {
        if (owners[j * 5 + 2] != next || owners[j * 5 + 3] > h[3] - next)
            return false;
        next += owners[j * 5 + 3];
    }
    if (next != h[3])
        return false;
    for (U j = 0; j < h[4]; ++j) {
        auto b = q.body(j);
        if (b.decl >= h[3] || b.value >= h[3] || b.kind >= h[7])
            return false;
    }
    for (U i = 0; i < h[3]; ++i) {
        auto n = q.node(i);
        auto s = q.syntax(i);
        if (Typed && n.kind < h[7]) {
            auto t = q.typed()[i];
            if ((q.eq(n.kind, "Field") && s.tag >= h[7]) || t.before >= h[7] || t.after >= h[7] || t.adjustments >= h[7] ||
                t.path >= h[7] || t.args >= h[7] || t.scalar > U64)
                return false;
        }
        if (n.parent >= h[3] || n.name >= h[7] || n.op >= h[7] || n.kind >= h[7] || s.offset > h[9] ||
            s.count > h[9] - s.offset || (n.target == 2 && n.index >= h[3]))
            return false;
        for (U j = 0; j < s.count; ++j)
            if (q.edges(i)[j] >= h[3])
                return false;
    }
    if (Typed)
        for (U j = 0; j < h[2]; ++j) {
            U bindings = 0;
            auto range = owners + j * 5;
            for (U i = range[2]; i < range[2] + range[3]; ++i) {
                if (q.op(i, "Binding") && ++bindings > 64) {
                    fprintf(stderr, "too many CFG places in owner %u\n", range[0]);
                    return false;
                }
            }
        }
    return true;
}

void save_file(const char *path, const void *p, size_t n) {
    FILE *f = fopen(path, "wbx");
    if (!f || fwrite(p, 1, n, f) != n || fclose(f)) {
        perror(path);
        exit(1);
    }
}
