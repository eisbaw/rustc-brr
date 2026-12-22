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
HD U mask(U bits) { return bits >= 32 ? ~0u : (1u << bits) - 1; }
HD U slice(U range, U col) {
    U x = range & 65535, y = range >> 16, start = 32 * col;
    if (start > y || x >= start + 32)
        return 0;
    return mask(y + 1 - start) & ~mask(x > start ? x - start : 0);
}
struct Graph {
    U n, freeCount, bits, stride, seeds;
    U *matrix, *missing;
    const U *allowed, *ranges, *index, *edges;
    HD Graph(const U *p, U *out, U *values)
        : n(p[2]), freeCount(p[3]), bits(p[4]), stride((bits + 31) / 32), seeds(p[5]),
          matrix(values + p[0]), missing(out + p[1]), allowed(p + 6), ranges(allowed + freeCount),
          index(ranges + 2 * seeds), edges(index + n + 1) {}
    HD U initial(U i, U col) const {
        // The lifetime 'static has an implicit edge to every region.
        if (!i)
            return mask(bits - 32 * col);
        return (i < freeCount && !col) ? 1u << i : 0;
    }
    HD void obligation(U i, U row) const { missing[i] = row & mask(freeCount) & ~allowed[i]; }
};
#ifdef __CUDACC__
// Point sets form a product lattice. No dependence crosses a word column
// or a body. Each CTA can decide convergence independently, even on cycles.
template <bool Cooperative> __global__ void regions(const U *raw, U *out) {
    __shared__ U a[1024], b[1024];
    U j = blockIdx.x, col = raw[4 + 2 * j], t = threadIdx.x;
    Graph g(raw + 3 + 2 * raw[0] + raw[3 + 2 * j], out, out + raw[2]);
    for (U i = t; i < g.n; i += blockDim.x)
        a[i] = g.initial(i, col);
    __syncthreads();
    for (U i = t; i < g.seeds; i += blockDim.x) {
        U value = slice(g.ranges[2 * i + 1], col);
        if (value)
            atomicOr(a + g.ranges[2 * i], value);
    }
    __syncthreads();
    U *src = a, *dst = b;
    for (;;) {
        bool changed = false;
        // A warp owns a consecutive group of rows. All 32 lanes,
        // including inactive tail rows, participate in every collective.
        U lane = t % 32;
        for (U base = t - lane; base < g.n; base += blockDim.x) {
            U i = base + lane;
            U lo = i < g.n ? g.index[i] : 0;
            U hi = i < g.n ? g.index[i + 1] : 0;
            U extra = 0;
            if constexpr (Cooperative) {
                U heavy = __ballot_sync(~0u, hi - lo > 8);
                while (heavy) {
                    int owner = __ffs(heavy) - 1;
                    U begin = __shfl_sync(~0u, lo, owner);
                    U end = __shfl_sync(~0u, hi, owner);
                    U partial = 0;
                    for (U k = begin + lane; k < end; k += 32)
                        partial |= src[g.edges[k]];
                    U bits = __reduce_or_sync(~0u, partial);
                    if (lane == U(owner))
                        extra = bits;
                    heavy &= heavy - 1;
                }
                if (hi - lo > 8)
                    lo = hi;
            }
            if (i < g.n) {
                U v = src[i] | extra;
                for (U k = lo; k < hi; k++)
                    v |= src[g.edges[k]];
                dst[i] = v;
                changed |= v != src[i];
            }
        }
        if (!__syncthreads_or(changed))
            break;
        U *tmp = src;
        src = dst;
        dst = tmp;
    }
    for (U i = t; i < g.n; i += blockDim.x) {
        g.matrix[i * g.stride + col] = src[i];
        if (!col && i < g.freeCount)
            g.obligation(i, src[i]);
    }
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
