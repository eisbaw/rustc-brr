// One warp per caller, including functions lowered before flow::bodies.
// A transposed row gives adjacent offset lanes adjacent caller masks.
static_assert(MaxBodies % 32 == 0);
constexpr U MaskWords = MaxBodies / 32;
DEVICE void collectEdges(Workspace &w, U b, U count) {
    auto &j = w.jobs[b];
    U lane = threadIdx.x;
    __shared__ U targets[MaskWords];
    if (lane < MaskWords)
        targets[lane] = 0;
    __syncwarp();
    bool invalid = false;
    for (U k = lane; k < j.nir; k += 32) {
        if (j.ir[k].op != Dispatch)
            continue;
        U target = j.ir[k].target - 1;
        if (target >= count)
            invalid = true;
        else
            atomicOr(&targets[target / 32], 1u << (target % 32));
    }
    __syncwarp();
    if (lane < MaskWords)
        w.edges[lane][b - 1] = targets[lane];
    if (__any_sync(0xffffffff, invalid) && !lane)
        j.reason = Dependency;
}

// All lanes participate. Publish one immutable failed set per iteration.
// The block vote separates readers from the next round of writers.
DEVICE U propagate(const Arena &a, Workspace &w, U lane, bool live, U error) {
    __shared__ U failed[MaskWords];
    U edges[MaskWords];
#pragma unroll
    for (U k = 0; k < MaskWords; k++)
        edges[k] = live && !error ? w.edges[k][lane] : 0;
    for (U round = 0; round < a.out.bodies; ++round) {
        U bits = __ballot_sync(0xffffffff, error != 0);
        if (!(lane % 32))
            failed[lane / 32] = bits;
        __syncthreads();
        U hits = 0;
#pragma unroll
        for (U k = 0; k < MaskWords; k++)
            hits |= edges[k] & failed[k];
        bool newlyFailed = !error && hits;
        if (!__syncthreads_or(newlyFailed))
            break;
        if (newlyFailed) {
            error = Dependency;
            w.jobs[lane + 1].at = a.out.body[lane + 1].symbol_at;
        }
    }
    return error;
}
