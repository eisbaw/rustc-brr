#pragma once
// Shared lifetime set representation and device fixed point for the
// offline oracle replay and the live rustc query provider.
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
        // A component graph supplies explicit seeds for all endpoints.
        if (!freeCount)
            return 0;
        // The lifetime 'static has an implicit edge to every region.
        if (!i)
            return mask(bits - 32 * col);
        return (i < freeCount && col == i / 32) ? 1u << (i % 32) : 0;
    }
    HD void obligation(U i, U row) const { missing[i] = row & mask(freeCount) & ~allowed[i]; }
};
#ifdef __CUDACC__
// Point sets form a product lattice. No dependence crosses a word column
// or a body. Each CTA can decide convergence independently, even on cycles.
template <bool Cooperative> __device__ void propagate(Graph g, U col, U t, U *wide = nullptr) {
    __shared__ U smallA[1024], smallB[1024];
    U *a = g.n <= 1024 ? smallA : wide;
    U *b = g.n <= 1024 ? smallB : wide + g.n;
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
#endif
