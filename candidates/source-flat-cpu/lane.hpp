#pragma once
#include <algorithm>
#include <cstdint>
#include <utility>

// CPU schedule: an independent host thread owns a whole crate, including all
// scratch and counters. Each block executes with exactly one lane. No blocks
// of the same crate run concurrently. Reductions therefore have a single
// contributor, and read-modify-write primitives preserve their old-value result.
#define FLAT_SOURCE_CPU
#define __global__
#define __device__
#define __host__
#define __shared__
#define __ffs __builtin_ffs
#define __ffsll __builtin_ffsll

using std::max;
using std::min;
struct Index {
    unsigned x;
};
constexpr Index threadIdx{0}, blockDim{1};
thread_local Index blockIdx{};
inline void __syncthreads() {}
inline bool __syncthreads_or(bool changed) { return changed; }

template <class T, class V> T atomicAdd(T *p, V value) { return std::exchange(*p, T(*p + value)); }
template <class T, class V> T atomicSub(T *p, V value) { return std::exchange(*p, T(*p - value)); }
template <class T, class V> T atomicOr(T *p, V value) { return std::exchange(*p, T(*p | value)); }
template <class T, class V> T atomicMax(T *p, V value) {
    return std::exchange(*p, max(*p, T(value)));
}
template <class T, class V> T atomicMin(T *p, V value) {
    return std::exchange(*p, min(*p, T(value)));
}
template <class T, class V> T atomicExch(T *p, V value) { return std::exchange(*p, T(value)); }
template <class T, class V, class W> T atomicCAS(T *p, V expected, W value) {
    return *p == T(expected) ? std::exchange(*p, T(value)) : *p;
}

template <class Phase> void blocks(unsigned n, Phase phase) {
    for (unsigned i = 0; i < n; ++i) {
        blockIdx.x = i;
        phase();
    }
    blockIdx.x = 0;
}
