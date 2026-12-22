// Preorder trees packed independently by the MIR provider. One lane handles
// a pair. Equal interned types skip whole subtrees, just as in NllTypeRelating.
__device__ U compose(U outer, U inner) {
    if (outer >= 2)
        return outer;
    if (inner == 3)
        return 3; // bivariant
    if (inner == 2)
        return 2;         // invariant
    return outer ^ inner; // contravariance reverses the relation
}

__device__ void compare_types(const U *p, U *out, U lane) {
    const U *job = p + 3 + lane * 6;
    auto a = p + job[0], b = p + job[1];
    auto end = a + a[3], right = b + b[3];
    U *result = out + job[3];
    U count = 0, variance[33], diag = 0;
    result[0] = ~0u;
    result[1] = a[2] != b[2];
    while (a < end && b < right) {
        U depth = a[4];
        if (depth != b[4] || depth > 32)
            return;
        U parent = depth ? variance[depth - 1] : job[2];
        // Under invariant ADT comparison rustc relates arguments
        // invariantly without looking up their declared variances.
        bool force = (a[5] & 4) && parent == 2;
        U v = compose(parent, force ? 2 : (a[5] & 3));
        // The pinned NllTypeRelating restores variance on return but
        // retains the first invariant diagnostic across sibling arguments.
        if (!diag && !force)
            diag = a[6];
        variance[depth] = v;
        if (v == 3 || (a[0] != 0 && a[2] == b[2])) {
            a += a[3];
            b += b[3];
            continue;
        }
        if (a[0] != b[0])
            return;
        if (!a[0]) {
            if (a[1] != b[1]) {
                for (U flip = 0; flip < 2; ++flip) {
                    if (v != flip && v != 2)
                        continue;
                    if (count >= job[4])
                        return;
                    U *edge = result + 2 + count++ * 3;
                    edge[0] = flip ? b[1] : a[1];
                    edge[1] = flip ? a[1] : b[1];
                    edge[2] = diag;
                }
            }
        } else if (a[1] != b[1] || a[7] != b[7]) {
            return;
        }
        a += 8;
        b += 8;
    }
    if (a == end && b == right)
        result[0] = count;
}

__device__ void relate_batch(U *p, U group, U t) {
    for (U i = group * Threads + t; i < p[2]; i += Groups * Threads)
        compare_types(p, p + p[0], i);
    __syncthreads();
}
