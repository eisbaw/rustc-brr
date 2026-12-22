// Only square delimiters use the reverse rank table. For identifier tokens
// the same slot can hold the result of the existing Rust keyword check.
namespace graph_tables {
__device__ inline void index_name(const char *text, const Token *tokens, U n, TokenIndex index, U i) {
    if (i < n && tokens[i].kind == Name)
        index.squareRank[i] = source::Cursor{text, tokens, i, n}.ident();
}
#ifdef __CUDACC__
__global__ void indexNames(const char *text, const Token *tokens, U n, const Rank *tiles,
                           TokenIndex index) {
    U i = blockIdx.x * Tile + threadIdx.x;
    Rank present = i < n ? classify(tokens[i]) : Rank{};
    Rank total = add(tiles[blockIdx.x], scan(present));
    if (present.words)
        index_one(index, i, {total.words - present.words, total.squares - present.squares}, present);
    index_name(text, tokens, n, index, i);
}
#endif
} // namespace graph_tables
