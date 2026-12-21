#pragma once

struct Key { U unit, item; };
enum Stage { Simplify, Transform, Lower, Emit };

// Trace only on separate, unscored launches. The global timer is common
// across SMs, unlike clock64(). Capture the lifetime of each lowering CTA.
__device__ Wide timestamp() {
    Wide time;
    asm volatile("mov.u64 %0, %%globaltimer;" : "=l"(time));
    return time;
}

template <Stage stage, bool pointers, bool trace = false>
__global__ void items(Unit *units, const Key *compact) {
    Key k = compact ? compact[blockIdx.x] : Key{blockIdx.y, blockIdx.x};
    auto &u = units[k.unit];
    auto x = u.image;
    if (k.item >= x.h().items) return;
    if constexpr (pointers) x.bound = u.table[k.item];
    else x.bound = {}; // Static indexed control, no runtime owner check.
    if constexpr (stage == Simplify) wide::simplify_block(k.item, x, u.input, u.counts);
    if constexpr (stage == Transform) ssa::transform_block(k.item, x, u.input, nullptr);
    if constexpr (stage == Lower) {
        if constexpr (trace)
            if (!threadIdx.x && x.item(k.item).kind == 1) u.trace[k.item].begin = timestamp();
        wide::lower_wide_block(k.item, x, u.code, u.pieces, true);
        if constexpr (trace) {
            __syncthreads();
            if (!threadIdx.x && x.item(k.item).kind == 1) u.trace[k.item].end = timestamp();
        }
    }
    if constexpr (stage == Emit) write_object_block(k.item, x, u.pieces, u.code, u.output);
}

__global__ void layout(Unit *units) {
    auto &u = units[blockIdx.y];
    plan_block(u.image, u.pieces, u.output, u.capacity);
}

// No intermediate count or size readback. Publish only the completed object
// and rejection counters. The stream completion event fences the mapped writes.
__global__ void publish_units(Unit *units) {
    auto &u = units[blockIdx.y];
    if (!threadIdx.x && !blockIdx.x)
        *reinterpret_cast<Counts *>(u.mapped + u.capacity) = *u.counts;
    auto *src = reinterpret_cast<const unsigned char *>(u.output);
    if (u.output->size > u.capacity - 8) return;
    for (U i = blockDim.x * blockIdx.x + threadIdx.x; i < u.output->size + 8;
         i += gridDim.x * blockDim.x)
        u.mapped[i] = src[i];
}
