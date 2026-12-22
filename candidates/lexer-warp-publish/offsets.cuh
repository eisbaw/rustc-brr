// The emission barrier has completed. Scan in BFS order so even a failed
// fragment selects the same diagnostic as the serial encoder.
__device__ void indexFragments(U b, U lane) const {
    auto &g = bodies[b];
    auto &r = w.reach[b];
    U bytes = g.header;
    for (U base = 0; base < r.count; base += 32) {
        U i = base + lane;
        U pc = i < r.count ? r.pcs[i] : 0;
        auto &f = w.fragments[pc];
        U n = i < r.count ? f.count : 0;
        U invalid = __ballot_sync(~0u, i < r.count && (f.failure || n > sizeof(f.words)));
        if (invalid) {
            if (lane == U(__ffs(invalid) - 1))
                g.fail(f.failure ? f.failure : 424, w.m.code[pc].site);
            return;
        }
        U sum = n;
        for (U d = 1; d < 32; d *= 2) {
            U lower = __shfl_up_sync(~0u, sum, d);
            if (lane >= d)
                sum += lower;
        }
        if (i < r.count)
            f.offset = bytes + sum - n;
        bytes += __shfl_sync(~0u, sum, 31);
    }
    if (!lane) {
        if (!bytes)
            g.fail(425, w.q.body(b).item);
        rows[b].bytes = bytes;
    }
}
