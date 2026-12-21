#pragma once
constexpr U width = 32;
struct Tile {
    Weight weight[width];
    U start[width], count[width], offset[width];
};
struct Tiled {
    static constexpr auto name = "tiled";
    Tile *tiles;
    U *edges;
    Tiled(void *base, U count) : tiles((Tile *)base), edges((U *)(tiles + (count + width - 1) / width)) {}
    // Adjacent lanes read the same dependency ordinal with unit stride.
    static size_t bytes(const Graph &g) {
        size_t bytes = 0;
        U longest = 0;
        for (U i = 0; i < g.rows.size(); ++i) {
            longest = std::max(longest, g.rows[i].count);
            if ((i + 1) % width == 0 || i + 1 == g.rows.size()) {
                bytes += sizeof(Tile) + width * longest * sizeof(U);
                longest = 0;
            }
        }
        return bytes;
    }
    void pack(const Graph &g) {
        std::memset(tiles, 0, bytes(g));
        U offset = 0, longest = 0;
        for (U i = 0; i < g.rows.size(); ++i) {
            const Row &r = g.rows[i];
            Tile &t = tiles[i / width];
            U lane = i % width;
            t.weight[lane] = r.weight;
            t.start[lane] = r.start;
            t.count[lane] = r.count;
            t.offset[lane] = offset + lane;
            for (U j = 0; j < r.count; ++j)
                edges[offset + lane + width * j] = g.edges[r.start + j];
            longest = std::max(longest, r.count);
            if (lane + 1 == width) {
                offset += width * longest;
                longest = 0;
            }
        }
    }
    void fix(Result *, U) {}
    __device__ Row get(U i) const {
        const Tile &t = tiles[i / width];
        U lane = i % width;
        return {t.weight[lane], t.start[lane], t.count[lane]};
    }
    __device__ Result *child(U i, Row, U j, Result *out) const {
        return out + edges[tiles[i / width].offset[i % width] + width * j];
    }
};
