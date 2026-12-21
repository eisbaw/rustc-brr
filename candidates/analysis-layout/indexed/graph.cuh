#pragma once
struct Indexed {
    static constexpr auto name = "indexed";
    Row *rows;
    U *edges;
    Indexed(void *base, U count) : rows((Row *)base), edges((U *)(rows + count)) {}
    static size_t bytes(const Graph &g) {
        return g.rows.size() * sizeof(Row) + g.edges.size() * sizeof(U);
    }
    void pack(const Graph &g) {
        std::copy(g.rows.begin(), g.rows.end(), rows);
        std::copy(g.edges.begin(), g.edges.end(), edges);
    }
    void fix(Result *, U) {}
    __device__ Row get(U i) const { return rows[i]; }
    __device__ Result *child(U, Row r, U j, Result *out) const {
        return out + edges[r.start + j];
    }
};
