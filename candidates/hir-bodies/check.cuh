// Each lane owns an entire HIR body. The compiler shares method tables
// between receivers. IDs are local to the submitting compiler invocation.
constexpr U BodyWords = 24, MethodWords = 12, ResultWords = 16;
HD void check_body(const U *p, U i, U *out) {
    // All nonzero verdicts are explicit. 1 = unsupported method, 2 = checked.
    // Malformed inputs and contradictions in supported bodies are fatal.
    for (U k = 0; k < ResultWords; ++k)
        out[k] = 0;
    if (p[0] < 3 || p[2] > (p[0] - 3) / BodyWords || i >= p[2])
        return;
    const U *b = p + 3 + BodyWords * i;
    // [root, method symbol, receiver use, argument use, binding0, binding1,
    // type0, type1, trait, life, ctor crate/index, value item, error item,
    // value trait, output subject0/1, table offset/count, facts offset/count,
    // impl type, error associated impl term, sized trait].
    if (b[17] < 3 + p[2] * BodyWords || b[17] > p[0] || b[18] > (p[0] - b[17]) / MethodWords ||
        b[19] < 3 + p[2] * BodyWords || b[19] > p[0] || b[20] > (p[0] - b[19]) / 3)
        return;
    const U *m = nullptr;
    for (U k = 0; k < b[18]; ++k) {
        const U *d = p + b[17] + MethodWords * k;
        if (d[0] == b[1] && d[2] == b[8]) {
            if (m)
                return;
            m = d;
        }
    }
    out[1] = b[0];
    if (!m) {
        out[0] = 1;
        return;
    }
    // Bind variables from HIR uses and infer the two type substitutions.
    if (b[4] == b[5] || b[2] != b[4] || b[3] != b[5])
        return;
    U subst[3] = {0, 0, 0};
    for (U j = 0; j < 2; ++j) {
        U var = m[3 + j];
        if ((var != 0 && var != 2) || subst[var])
            return;
        subst[var] = b[6 + j];
    }
    if (!subst[0] || !subst[2] || subst[0] != b[21] || !b[22] || !b[9])
        return;
    // Match the declared obligations on the inferred generic and lifetime.
    U sized = 0, bound = 0;
    for (U k = 0; k < b[20]; ++k) {
        const U *f = p + b[19] + k * 3;
        if (f[0] == subst[2]) {
            sized |= f[1] == b[23] && !f[2];
            bound |= f[1] == m[9] && f[2] == b[9];
        }
    }
    // Unify the expected constructor and both associated type projections.
    if (!sized || !bound || m[5] != b[10] || m[6] != b[11] || m[7] != b[12] || m[8] != b[13] ||
        m[9] != b[14] || m[10] != 2 || m[11] != 0 || subst[m[10]] != b[15] || subst[m[11]] != b[16])
        return;
    out[2] = m[1];
    out[3] = subst[0];
    out[4] = b[9];
    out[5] = subst[2];
    out[6] = m[7];
    out[7] = b[22];
    // Node slots: param, pattern, local (twice), call, block, body.
    // The final three share the instantiated return constructor.
    for (U j = 0; j < 2; ++j)
        for (U k = 0; k < 3; ++k)
            out[8 + j * 3 + k] = subst[m[3 + j]];
    out[14] = m[6];
    out[15] = m[5];
    out[0] = 2;
#if defined(BODY_DENY) && defined(__CUDA_ARCH__)
    if (!i) out[0] = 0;
#endif
}
#ifdef __CUDACC__
__device__ void body_batch(U *p, U g, U t) {
    for (U i = g * Threads + t; i < p[2]; i += Groups * Threads)
        check_body(p, i, p + p[0] + ResultWords * i);
    __syncthreads();
}
#else
extern "C" void host_bodies(U *p) {
    for (U i = 0; i < p[2]; ++i)
        check_body(p, i, p + p[0] + ResultWords * i);
}
#endif
