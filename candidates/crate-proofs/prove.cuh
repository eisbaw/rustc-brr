// Each lane proves one positive clause over a postorder type tree, using
// unsolved bounds from that body's parameter environment. Result bits are
// WellFormed, Sized, MetaSized. A malformed program never succeeds.
#ifdef LIVE_BOUNDS
#include "../hir-bounds/rules.cuh"
#endif
HD U prove(const U *p, const U *j) {
#ifdef LIVE_BOUNDS
    if (j[4] == 8)
        return prove_bound(p, j);
#endif
    U stack[32], top = 0;
    for (U i = j[0]; i < j[1]; ++i) {
        U ins = p[i], op = ins & 255, arg = ins >> 8;
        U bits = 0;
        switch (op) {
        case 1: // scalar
            bits = 7;
            break;
        case 2: // str
            bits = 5;
            break;
        case 3: // generic parameter
            bits = 1;
            for (U k = j[2]; k < j[3]; ++k)
                if ((p[k] >> 8) == arg)
                    bits |= p[k] & 6;
            break;
        case 4: // pointer or reference with no outlives obligations
        case 5: // slice
        case 6: // tuple field other than the tail
        case 7: // nominal argument bound
            if (!top)
                return 0;
            bits = stack[--top];
            if (op == 4)
                bits = (bits & 1) | 6;
            else if (op == 5)
                bits = 4 | ((bits & 3) == 3);
            else if (op == 6)
                bits = ((bits & 3) == 3);
            else
                bits = (bits & arg) == arg;
            break;
        case 8: // tuple, final element determines sizedness
        case 9: // nominal type with unconditional layout size
            if (top < arg)
                return 0;
            bits = (op == 8 && arg) ? stack[top - 1] : 7;
            for (U k = 0; k < arg; ++k)
                if (!(stack[--top] & 1))
                    bits &= ~1u;
            break;
        default:
            return 0;
        }
        if (top == 32)
            return 0;
        stack[top++] = bits;
    }
    return top == 1 && (stack[0] & j[4]) == j[4];
}

#ifdef __CUDACC__
__device__ void prove_batch(U *p, U group, U t) {
    for (U i = group * Threads + t; i < p[2]; i += Groups * Threads)
        p[p[0] + i] = prove(p, p + 3 + i * 5);
    __syncthreads();
}
#endif
