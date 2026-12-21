#pragma once
// Only operate directly on allocated scalars. Zero canonical high bits
// are preserved across narrow locals and ABI boundaries by the selector.
__host__ __device__ inline bool canonical_literal(const Arg &a) {
    return a.tag == 1 && scalar(bytes(a)) &&
           (bytes(a) == 8 || !((Wide(a.a) | (Wide(a.b) << 32)) >> (8 * bytes(a))));
}
template <class Emitter> __device__ bool scalar_emit(Emitter &e, const Ins &s, bool wide) {
    auto x = e.x;
    if (!(x.policy & ssa::Registers) || s.op < Copy || s.op > Ge || s.aux == 128 ||
        (wide && s.dst) || (s.op == Div || s.op == Rem || s.op == Shl || s.op == Shr))
        return false;
    auto reg = [&](Arg a) {
        return a.tag == 8 && a.a < e.f.locals && !a.b && !a.c && scalar(bytes(a)) &&
                       size_of(local_type(x, e.f, a.a)) == bytes(a)
                   ? e.regs.reg[a.a]
                   : 0u;
    };
    Arg a = s.args[0], b = s.args[1], dst = s.args[2];
    U d = reg(dst), r = reg(a), other = reg(b), n = bytes(dst);
    if (!d || (!r && !canonical_literal(a)) || (s.op != Copy && !other && !canonical_literal(b)))
        return false;
    auto &out = e.out;
    atomicAdd(&x.stats->direct, 1u);
    if (s.op == Copy) {
        if (!r)
            out.constant(d, a.a, a.b);
        else if (r != d)
            out.move(d, r);
        if (n < bytes(a))
            out.narrow(d, n * 8);
        return true;
    }
    if (!r) {
        out.constant(9, a.a, a.b);
        r = 9;
    }
    bool small = b.tag == 1 && !b.b && b.a < 4096;
    if (s.op >= Eq) {
        if (small)
            out.emit(0xf100001f | (b.a << 10) | (r << 5));
        else {
            if (!other) {
                out.constant(10, b.a, b.b);
                other = 10;
            }
            out.emit(0xeb00001f | (other << 16) | (r << 5));
        }
        const U inverse[] = {1, 0, 2, 8, 9, 3};
        out.emit(0x9a9f07e0 | (inverse[s.op - Eq] << 12) | d);
        return true;
    }
    // A W-register write zero-extends to 64 bits.
    U sf = n > 4 ? 0x80000000u : 0;
    U step = b.a - 1;
    if ((x.policy & ssa::Loops) && small && s.op == Mul && step && !(step & (step - 1))) {
        // Loop induction of the form x = (2^k+1) * x.
        out.emit(sf | 0x0b000000 | (r << 16) | ((__ffs(step) - 1) << 10) | (r << 5) | d);
        atomicAdd(&x.stats->reduced, 1u);
    } else if (small && (s.op == Add || s.op == Sub))
        out.emit(sf | (s.op == Add ? 0x11000000 : 0x51000000) | (b.a << 10) | (r << 5) | d);
    else {
        if (!other) {
            out.constant(10, b.a, b.b);
            other = 10;
        }
        U op = s.op == Add   ? 0x0b000000
               : s.op == Sub ? 0x4b000000
               : s.op == Mul ? 0x1b007c00
               : s.op == And ? 0x0a000000
               : s.op == Or  ? 0x2a000000
                             : 0x4a000000;
        out.emit(sf | op | (other << 16) | (r << 5) | d);
    }
    if (n < 4)
        out.narrow(d, 8 * n);
    return true;
}
