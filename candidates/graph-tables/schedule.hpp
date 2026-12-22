#pragma once
#include "../source-unicode/lower.hpp"

namespace graph_tables {
using namespace bundle;

constexpr U Tile = 256;
constexpr U RowLanes = 128;
constexpr U BlocksPerTable = MaxRows / RowLanes + 1; // include the first overflow diagnostic
constexpr U TableLimit = 4;
struct Rank {
    U words, squares;
};
__device__ inline Rank add(Rank a, Rank b) { return {a.words + b.words, a.squares + b.squares}; }
__device__ inline Rank classify(Token t) {
    return {t.len && t.kind != Blank, t.kind == '[' || t.kind == ']'};
}
__device__ inline void index_one(TokenIndex index, U pos, Rank base, Rank present) {
    if (present.words)
        index.positions[base.words] = pos;
    if (present.squares) {
        index.squareRank[pos] = base.squares;
        index.squares[base.squares] = pos;
        index.wordRank[base.squares] = base.words;
    }
}

__device__ inline void lower_row(const char *text, const Token *tokens, const Catalog &p, TokenIndex index,
                                 U *out, Status *status, U table, U row, bool witness) {
    if (!p.count || table >= p.tables || row > MaxRows)
        return;
    auto d = p.defs[p.methods + p.searches + p.wrappers + table];
    if (row >= index.entries(d))
        return;
    // A row consists of a scalar and comma or (scalar,scalar) and
    // comma. Only the last comma can be absent. At the first invalid
    // token the stride is still exact, so atomicMin retains that error.
    U start = index.positions[index.rank(d.start) + 1 + row * (d.width == 8 ? 6 : 2)];
    bundle::Read r{{text, tokens, start, d.end}, status};
    if (!r.check(row < MaxRows))
        return;
    U at = DataBase + table * DataWords + row * (d.width / 4);
    if (d.width == 8)
        r.need('(');
    U lo = r.literal(), hi = 0;
    if (d.width == 8) {
        r.need(',');
        hi = r.literal();
        r.need(')');
    }
    if (!r.eat(','))
        r.check(r.pos == r.end);
    if (!r.ok)
        return;
    out[at] = lo;
    if (d.width == 8)
        out[at + 1] = hi;
#ifndef FLAT_SOURCE_CPU
    if (witness)
        printf("table_row table=%u row=%u block=%u thread=%u start=%u at=%u lo=%u hi=%u\n", table, row,
               blockIdx.x, threadIdx.x, start, at, lo, hi);
#endif
}

inline bool enabled() {
    auto mode = getenv("GPU_PARALLEL_TABLES");
    if (mode && strcmp(mode, "1"))
        fail("expected GPU_PARALLEL_TABLES=1");
    return mode != nullptr;
}

// Three dense arrays, one reverse map and a terminal delimiter sentinel.
// Shape depends only on the already validated input length.
inline TokenIndex storage(U *p, U n) { return {p, p + n, p + 2 * n, p + 3 * n + 1}; }
#ifdef FLAT_SOURCE_CPU
inline void compile_indexed(const U *raw, Token *tokens, Catalog &catalog, U *out, Status *status, U n,
                            U *scratch, Wide nonce) {
    auto index = storage(scratch, n);
    Rank next{};
    for (U i = 0; i < n; i++) {
        auto present = classify(tokens[i]);
        index_one(index, i, next, present);
        next = add(next, present);
    }
    index.squares[next.squares] = n;
    auto *text = reinterpret_cast<const char *>(raw + 14);
    resolve_one(text, tokens, &catalog, status, &index);
    for (U i = 0; i < catalog.count; i++)
        lower_one(raw, tokens, &catalog, out, status, i, &index);
    if (catalog.count)
        for (U t = 0; t < catalog.tables; t++) {
            const auto &d = catalog.defs[catalog.methods + catalog.searches + catalog.wrappers + t];
            U count = min(index.entries(d), MaxRows + 1);
            for (U r = 0; r < count; r++)
                lower_row(text, tokens, catalog, index, out, status, t, r, false);
        }
    fprintf(stderr, "CPU tables bytes=%u scratch=%zu witness=0 nonce=%llu\n", n, (4 * n + 1) * sizeof(U), (unsigned long long)nonce);
}
#else
__device__ inline Rank warp_sum(Rank x) {
    for (U delta = 1; delta < 32; delta *= 2) {
        Rank prev{__shfl_up_sync(~0u, x.words, delta), __shfl_up_sync(~0u, x.squares, delta)};
        if ((threadIdx.x & 31) >= delta)
            x = add(x, prev);
    }
    return x;
}

// Inclusive scan of a pair of counts across one complete tile.
__device__ inline Rank scan(Rank x) {
    __shared__ Rank totals[Tile / 32];
    U warp = threadIdx.x / 32, lane = threadIdx.x % 32;
    Rank local = warp_sum(x);
    if (lane == 31)
        totals[warp] = local;
    __syncthreads();
    Rank prior = warp_sum(lane < Tile / 32 ? totals[lane] : Rank{});
    Rank before{__shfl_sync(~0u, prior.words, (warp + 31) % 32),
                __shfl_sync(~0u, prior.squares, (warp + 31) % 32)};
    __syncthreads();
    return warp ? add(local, before) : local;
}

__global__ void countTiles(const Token *tokens, U n, Rank *tiles) {
    U i = blockIdx.x * Tile + threadIdx.x;
    Rank present = i < n ? classify(tokens[i]) : Rank{};
    U words = __syncthreads_count(present.words);
    U squares = __syncthreads_count(present.squares);
    if (!threadIdx.x)
        tiles[blockIdx.x] = {words, squares};
}

__global__ void prefixTiles(Rank *tiles, U count, TokenIndex index, U n) {
    __shared__ Rank carry;
    if (!threadIdx.x)
        carry = {};
    __syncthreads();
    for (U base = 0; base < count; base += Tile) {
        U i = base + threadIdx.x;
        Rank here = i < count ? tiles[i] : Rank{};
        Rank total = add(carry, scan(here));
        if (i < count)
            tiles[i] = {total.words - here.words, total.squares - here.squares};
        __syncthreads();
        if (threadIdx.x == Tile - 1)
            carry = total;
        __syncthreads();
    }
    if (!threadIdx.x)
        index.squares[carry.squares] = n;
}

__global__ void indexTokens(const Token *tokens, U n, const Rank *tiles, TokenIndex index) {
    U i = blockIdx.x * Tile + threadIdx.x;
    Rank present = i < n ? classify(tokens[i]) : Rank{};
    Rank total = add(tiles[blockIdx.x], scan(present));
    if (present.words)
        index_one(index, i, {total.words - present.words, total.squares - present.squares}, present);
}

__global__ void resolveIndexed(const char *s, Token *tokens, Catalog *p, Status *error, TokenIndex index) {
    resolve_one(s, tokens, p, error, &index);
}
__global__ void lowerBodies(const U *raw, const Token *tokens, const Catalog *prog, U *out, Status *status,
                            TokenIndex index) {
    lower_one(raw, tokens, prog, out, status, blockIdx.x, &index);
}
__global__ void lowerRows(const char *s, const Token *tokens, const Catalog *p, U *out, Status *status,
                          TokenIndex index, bool witness) {
    lower_row(s, tokens, *p, index, out, status, blockIdx.x / BlocksPerTable,
              (blockIdx.x % BlocksPerTable) * RowLanes + threadIdx.x, witness);
}
#ifndef GRAPH_SOURCE_LIBRARY
inline void enqueue(Arena &arena, const U *raw, Token *tokens, Catalog *catalog, U *out, Status *status,
                    U n, Wide nonce) {
    auto stream = arena.stream;
    const auto *text = reinterpret_cast<const char *>(raw + 14);
    U count = (n + Tile - 1) / Tile;
    bool witness = getenv("GPU_TABLE_WITNESS") != nullptr;
    auto index = storage(arena.device<U>(4 * n + 1), n);
    auto *tiles = arena.device<Rank>(count);
    countTiles<<<count, Tile, 0, stream>>>(tokens, n, tiles);
    CUDA(cudaGetLastError());
    prefixTiles<<<1, Tile, 0, stream>>>(tiles, count, index, n);
    CUDA(cudaGetLastError());
    indexTokens<<<count, Tile, 0, stream>>>(tokens, n, tiles, index);
    CUDA(cudaGetLastError());
    resolveIndexed<<<1, 1, 0, stream>>>(text, tokens, catalog, status, index);
    CUDA(cudaGetLastError());
    lowerBodies<<<MaxItems, 1, 0, stream>>>(raw, tokens, catalog, out, status, index);
    CUDA(cudaGetLastError());
    lowerRows<<<TableLimit * BlocksPerTable, RowLanes, 0, stream>>>(text, tokens, catalog, out, status, index,
                                                                    witness);
    CUDA(cudaGetLastError());
    fprintf(stderr, "GPU tables bytes=%u scratch=%zu witness=%u nonce=%llu\n", n,
            (4 * n + 1) * sizeof(U) + count * sizeof(Rank), unsigned(witness), (unsigned long long)nonce);
}
#endif
#endif
} // namespace graph_tables
