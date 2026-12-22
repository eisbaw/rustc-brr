// One warp per token. A lane searches one token of a candidate tile, or
// one tile minimum while skipping groups of nested tokens. Token IDs are
// one-based, tiles are zero-based. The first tile can be partial.
template <int Step> DEVICE int nextTile(const Arena &a, int tile, U limit, U lane) {
    int count = (a.out.tokens + 31) / 32;
    for (int first = tile + Step; first >= 0 && first < count; first += 32 * Step) {
        int t = first + Step * int(lane);
        U mask = __ballot_sync(~0u, t >= 0 && t < count && a.floor[t] <= limit);
        if (mask)
            return first + Step * (__ffs(mask) - 1);
    }
    return -1;
}

__global__ void pairWarps(const Source *s, Arena *a) {
    U lane = threadIdx.x % 32, i = (blockIdx.x * blockDim.x + threadIdx.x) / 32 + 1;
    View v{*s, *a};
    if (i > v.n())
        return;
    U depth = a->tokens[i].depth, kind = v.kind(i), file = v.file(i);
    if (depth > 256) {
        if (!lane)
            v.error(i, Delimiter);
        return;
    }
    Link link{};
    int start = (i - 1) / 32;
    bool needMate = close(kind);
    if (depth || needMate) {
        for (int tile = start; tile >= 0;) {
            U j = U(tile) * 32 + lane + 1;
            bool same = j < i && v.file(j) == file;
            bool opening = same && open(v.kind(j));
            U d = opening ? a->tokens[j].depth : ~0u;
            U parents = __ballot_sync(~0u, d < depth);
            U mates = __ballot_sync(~0u, d == depth);
            if (parents)
                link.parent = U(tile) * 32 + 32 - __clz(parents);
            if (needMate && mates) {
                U candidate = U(tile) * 32 + 32 - __clz(mates);
                // In malformed input an opening before the parent cannot be its mate.
                if (candidate > link.parent) {
                    link.mate = candidate;
                    needMate = false;
                }
            }
            if (link.parent || (!depth && !needMate) || !__any_sync(~0u, same || j == i))
                break;
            tile = nextTile<-1>(*a, tile, needMate ? depth : depth - 1, lane);
        }
        if ((depth && !link.parent) || needMate) {
            if (!lane)
                v.error(i, Delimiter);
            return;
        }
    }
    if (open(kind)) {
        for (int tile = start; tile >= 0; tile = nextTile<1>(*a, tile, depth, lane)) {
            U j = U(tile) * 32 + lane + 1;
            bool after = j > i && j <= v.n();
            U hits = __ballot_sync(~0u, after && a->tokens[j].depth <= depth);
            if (hits) {
                U candidate = U(tile) * 32 + __ffs(hits);
                if (v.file(candidate) == file && v.kind(candidate) == kind + (kind == '(' ? 1 : 2))
                    link.mate = candidate;
                break;
            }
        }
        if (!link.mate) {
            if (!lane)
                v.error(i, Delimiter);
            return;
        }
    }
    if (!lane)
        a->links[i] = link;
}
