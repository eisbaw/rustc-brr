// Device-only, rebuilt in the request stream after declaration discovery.
// Buckets narrow the search. Every candidate still needs exact name and
// visibility checks, including duplicate detection independent of list order.
struct Lookup {
    static constexpr U Buckets = 256, Limit = 16;
    static constexpr U Threads = Limit * 32;
    static_assert(Threads >= Buckets && Threads >= MaxBodies && Threads <= 1024);
    U bodies[Buckets], variants[Buckets], bodyNext[MaxBodies + 1],
        variantNext[Limit * MaxVariants + 1];
    bool layout;

    static DEVICE U bucket(Resolve q, U i) {
        if (!i || i > q.n())
            return 0;
        auto t = q.a.tokens[i];
        if (!t.len)
            return 0;
        auto p = q.src.bytes + t.at;
        return (t.len * 37 + U(p[0]) * 13 + U(p[t.len - 1])) % Buckets;
    }
};
