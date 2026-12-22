// Derive a set of predicates from independent MIR type trees. The clause's
// original ordinal fixes the order of its outputs across parallel lanes.
// 0 denotes an unresolved rule, 1 a proof. A poisoned output is fatal.
constexpr U Absent = ~0u;
constexpr U ResultWords = 1 + 3 * 12;

// Resolve a positive trait bound by the exact trait and self parameter.
// Only a unique environment lifetime may bind a region variable.
__device__ bool witness(const U *p, const U *node, U &bound) {
    U count = 0;
    for (U i = 0; i < p[3]; ++i) {
        const U *fact = p + 4 + i * 5;
        if (fact[0] == node[1] && fact[1] == node[2] && fact[2] == node[3] &&
            (fact[3] == Absent) == (node[4] == Absent)) {
            bound = fact[3];
            ++count;
        }
    }
    return count == 1;
}

// The device emits type:region and region:region predicates. Rust's
// existing NLL converter expands those into ordered edges and type tests.
__device__ bool emit(U *out, U &count, U kind, U a, U b) {
    for (U i = 0; i < count; ++i) {
        const U *old = out + 1 + i * 3;
        if (old[0] == kind && old[1] == a && old[2] == b)
            return true;
    }
    if (count == 12)
        return false;
    U *dst = out + 1 + count++ * 3;
    dst[0] = kind;
    dst[1] = a;
    dst[2] = b;
    return true;
}

__device__ void solve(const U *p, const U *job, U *out) {
    U stack[32], top = 0, count = 0;
    out[0] = 0;
    for (U i = job[0]; i < job[1]; i += 6) {
        const U *n = p + i;
        U bits = 1;
        switch (n[0]) {
        case 1: // scalar
            bits = 7;
            break;
        case 2: // str
            bits = 5;
            break;
        case 3: // generic type, derive Sized/MetaSized from the caller
            for (U k = 0; k < p[3]; ++k) {
                const U *f = p + 4 + k * 5;
                if (f[0] == n[1])
                    bits |= f[4];
            }
            break;
        case 4:   // trait membership
        case 5: { // projection's owner and declared bounds
            U region = Absent;
            if (!witness(p, n, region))
                return;
            // The marker follows from the associated item's declared
            // bound directly. Only WF and membership instantiate its owner.
            if (job[2] == 1 && region != n[4] &&
                (!emit(out, count, 1, region, n[4]) || !emit(out, count, 1, n[4], region)))
                return;
            bits |= n[5];
            break;
        }
        case 12: // a reference behind a borrow constrains its inner region
            if (top == 0 || !(stack[--top] & 1) || !emit(out, count, 1, n[1], n[2]))
                return;
            bits = 7;
            break;
        case 6: // reference: require the referent to outlive the loan
            if (top == 0 || !(stack[--top] & 1))
                return;
            // For &'outer &'inner T the visitor produces T:'outer before
            // T:'inner. The next node also requires 'inner:'outer.
            if (i + 6 < job[1] && n[6] == 12 && !emit(out, count, 2, n[1], n[8]))
                return;
            if (!emit(out, count, 2, n[1], n[2]))
                return;
            bits = 7;
            break;
        case 7: // require an ADT parameter or tuple element to satisfy its bounds
            if (!top || (stack[top - 1] & n[1]) != n[1])
                return;
            continue;
        case 8: // nominal aggregate
        case 9: // tuple
            if (n[1] > top)
                return;
            bits = n[0] == 9 && n[1] ? stack[top - 1] : 7;
            for (U k = 0; k < n[1]; ++k)
                if (!(stack[--top] & 1))
                    return;
            break;
        case 11: // sizedness of a reference or raw pointer, including fat pointers
            bits = 6;
            break;
        case 10: // primitive Copy and Clone, shared references and raw pointers
            if (n[1] < 1 || n[1] > 3 || (n[2] != 1 && n[2] != 2))
                return;
            break;
        default:
            return;
        }
        if (top == 32)
            return;
        stack[top++] = bits;
    }
    if (top == 1 && (stack[0] & job[2]) == job[2])
        out[0] = 1 + count;
}

__device__ void solve_batch(U *p, U group, U t) {
    for (U i = group * Threads + t; i < p[2]; i += Groups * Threads)
        solve(p, p + 4 + 5 * p[3] + 3 * i, p + p[0] + ResultWords * i);
    __syncthreads();
}
