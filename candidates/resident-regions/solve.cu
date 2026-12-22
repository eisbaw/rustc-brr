// Trusted graphs.py images only. The output starts with outstanding free
// region relations. Enclosing scopes can discharge these for nested bodies.
// The remaining rows contain the complete inferred region memberships.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#define HD __host__ __device__
#define CUDA(call)                                                                                 \
    do {                                                                                           \
        auto err = (call);                                                                         \
        if (err != cudaSuccess) {                                                                  \
            fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(err));                           \
            exit(2);                                                                               \
        }                                                                                          \
    } while (0)
#else
#include <omp.h>
#define HD
#endif
using U = uint32_t;
using Words = std::vector<U>;
static void check(bool ok) {
    if (!ok) {
        fprintf(stderr, "bad region batch\n");
        exit(2);
    }
}
#include "propagate.cuh"
#ifdef __CUDACC__
template <bool Cooperative> __global__ void regions(const U *raw, U *out) {
    U j = blockIdx.x, col = raw[4 + 2 * j], t = threadIdx.x;
    Graph g(raw + 3 + 2 * raw[0] + raw[3 + 2 * j], out, out + raw[2]);
    propagate<Cooperative>(g, col, t);
}
#else
// The CPU processes adjacent words together, updates in place and stops
// independently per body. No fixed pass count or GPU-sized CPU tasks.
static void solve(Graph g) {
    U *p = g.matrix;
    std::fill(p, p + g.n * g.stride, 0);
    for (U i = 0; i < g.freeCount; i++)
        p[i * g.stride] = g.initial(i, 0);
    for (U c = 1; c < g.stride; c++)
        p[c] = g.initial(0, c);
    for (U i = 0; i < g.seeds; i++) {
        U range = g.ranges[2 * i + 1];
        U *v = p + g.ranges[2 * i] * g.stride;
        for (U c = (range & 65535) / 32; c <= (range >> 16) / 32; c++)
            v[c] |= slice(range, c);
    }
    U changed;
    do {
        changed = 0;
        for (U i = 1; i < g.n; i++) {
            U *dst = p + i * g.stride;
            for (U j = g.index[i]; j < g.index[i + 1]; j++) {
                U *src = p + g.edges[j] * g.stride;
                for (U k = 0; k < g.stride; k++) {
                    changed |= src[k] & ~dst[k];
                    dst[k] |= src[k];
                }
            }
        }
    } while (changed);
    for (U i = 0; i < g.freeCount; i++)
        g.obligation(i, p[i * g.stride]);
}
#endif
int main(int argc, char **argv) {
    check(argc == 4);
    std::ifstream in(argv[1], std::ios::binary | std::ios::ate);
    std::streamoff bytes = in.tellg();
    check(bytes >= 12 && bytes < 128 * 1024 * 1024 && bytes % 4 == 0);
    Words raw(bytes / 4);
    check(bool(in.seekg(0).read(reinterpret_cast<char *>(raw.data()), bytes)));
    bool compact = std::string(argv[3]) == "resident";
    check(compact || std::string(argv[3]) == "full");
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    auto elapsed = [&]() {
        return std::chrono::duration<double, std::micro>(Clock::now() - start).count();
    };
    U count = raw[0], n = raw[1] + raw[2], returned = compact ? raw[2] : n;
    Words output(n);
#ifdef __CUDACC__
    U *device;
    CUDA(cudaMalloc(&device, bytes + 4ull * n));
    U *result = device + raw.size();
#else
    std::vector<Graph> bodies;
    for (U j = 0; j < count; j++)
        if (raw[4 + 2 * j] == 0)
            bodies.emplace_back(raw.data() + 3 + 2 * count + raw[3 + 2 * j], output.data(),
                                output.data() + raw[2]);
    int threads = 0;
#pragma omp parallel
    {
#pragma omp single
        threads = omp_get_num_threads();
    }
    check(threads == 8);
#endif
    printf("%.3f\n", elapsed());
    for (U i = 0; i < 17; i++) {
        start = Clock::now();
#ifdef __CUDACC__
        CUDA(cudaMemcpy(device, raw.data(), bytes, cudaMemcpyHostToDevice));
#ifdef WARP
        regions<true><<<count, 128>>>(device, result);
#else
        regions<false><<<count, 128>>>(device, result);
#endif
        CUDA(cudaGetLastError());
        CUDA(cudaMemcpy(output.data(), result, 4ull * returned, cudaMemcpyDeviceToHost));
#else
#pragma omp parallel for schedule(dynamic, 1)
        for (size_t j = 0; j < bodies.size(); j++)
            solve(bodies[j]);
#endif
        printf("%.3f\n", elapsed());
    }
    std::ofstream out(argv[2], std::ios::binary);
    out.write(reinterpret_cast<const char *>(output.data()), 4ull * returned);
    out.close();
    check(bool(out));
#ifdef __CUDACC__
    CUDA(cudaFree(device));
#endif
}
