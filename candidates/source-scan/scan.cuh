#pragma once
#include "../source-queries/index.hpp"

namespace source_scan {
constexpr U TileBytes = 1024;
struct Tile {
    U count;
    U positions[TileBytes];
};
constexpr U Warps = source::Threads / 32;
static_assert(source::Threads % 32 == 0 && Warps <= 32);

__device__ U warp_sum(U value, U lane) {
    for (U d = 1; d < 32; d *= 2) {
        U lower = __shfl_up_sync(~0u, value, d);
        if (lane >= d) value += lower;
    }
    return value;
}

// An exclusive offset per lane, with the block-wide sum in every lane.
// Empty lanes participate, including the tail of the final partial warp.
__device__ U prefix(U count, U &total) {
    __shared__ U sums[Warps];
    U warp = threadIdx.x / 32, lane = threadIdx.x % 32;
    U sum = warp_sum(count, lane);
    if (lane == 31) sums[warp] = sum;
    __syncthreads();
    if (!warp) {
        U carry = warp_sum(lane < Warps ? sums[lane] : 0, lane);
        if (lane < Warps) sums[lane] = carry;
    }
    __syncthreads();
    total = sums[Warps - 1];
    return (warp ? sums[warp - 1] : 0) + sum - count;
}

// Tile boundaries partition token start offsets. A name or comment can
// span any number of tiles without splitting or being counted twice.
__global__ void mark_tiles(const char *text, const source::Token *tokens, U bytes, Tile *tiles) {
    U first = blockIdx.x * TileBytes;
    auto &tile = tiles[blockIdx.x];
    U count = source::compact(min(bytes - first, TileBytes), tile.positions, TileBytes, [&](U i) {
        return source::declaration(text, tokens, first + i, bytes);
    });
    if (!threadIdx.x) tile.count = count;
}

__global__ void catalog_tiles(const U *request, const source::Token *tokens, source::Symbols *symbols,
                              U *tree, source::Limits cap, hir::Status *status, const Tile *tiles) {
    __shared__ U marks[source::MaxMarks];
    U id = threadIdx.x, first = id * TileBytes;
    U count = first < cap.bytes ? tiles[id].count : 0;
    U total, offset = prefix(count, total);
    if (total <= source::MaxMarks) {
        for (U i = 0; i < count; ++i)
            marks[offset + i] = first + tiles[id].positions[i];
    }
    __syncthreads();
    source::bind_declarations(request, tokens, symbols, tree, cap, status, marks, total);
}

// After the parser kernel every descriptor is available, or no descriptor
// may be read. Each lane owns a contiguous slice in declaration order.
__global__ void seal_offsets(U *tree, source::Limits cap, hir::Status *status, U *sizes) {
    auto &h = *reinterpret_cast<Header *>(tree);
    if (*status != ~0ull) {
        if (!threadIdx.x) h.items = 0;
        return;
    }
    auto *functions = reinterpret_cast<hir::Function *>(tree + 6);
    U count = h.items, width = (count + source::Threads - 1) / source::Threads;
    U first = threadIdx.x * width, stop = min(first + width, count);
    U nodes = 0;
    for (U i = first; i < stop; ++i) nodes += functions[i].count;
    U total, offset = prefix(nodes, total);
    for (U i = first; i < stop; ++i) {
        functions[i].first = offset;
        offset += functions[i].count;
        if (offset > cap.nodes) {
            // atomicMin picks the first offending function, as in source::seal.
            source::reject(status, i, 0, hir::Limit);
            break;
        }
    }
    if (threadIdx.x) return;
    if (total > cap.nodes) {
        h.items = 0;
        return;
    }
    h.ops = total;
    sizes[1] = count;
    sizes[2] = total;
}
} // namespace source_scan
