#pragma once
// GPU3 keeps the whole-backend item and instruction formats. Each local
// descriptor packs byte size, alignment and the rustc ABI component sizes.
// Place operands retain MIR indices through instruction selection.
constexpr U Memory = 0x33555047u;
constexpr U Typed = 0x34555047u;
constexpr U WideMir = 0x37555047u;
__host__ __device__ inline U wide_symbol(Image x, U i) { return x.p[6 + x.slots() * 12 + i]; }
__host__ __device__ inline bool memory_mode(U magic) { return magic == Memory || magic == Typed || magic == WideMir; }
constexpr U Reciprocal = ~0u; // internal device-only division hint
enum MemoryOp : U { Aggregate = 24, Address, Offset, Metadata, Panic };
struct Field {
    U offset;
    Arg value;
};
__host__ __device__ inline U bytes(const Arg &a) { return a.tag == 10 ? 16 : a.d & 65535; }
__host__ __device__ inline U size_of(U layout) { return layout & 0x8000 ? layout >> 16 : layout & 255; }
__host__ __device__ inline U alignment_of(U layout) { return (layout >> 8) & 127; }
__host__ __device__ inline U first_size(U layout) { return (layout >> 16) & 255; }
__host__ __device__ inline U second_size(U layout) { return (layout >> 24) & 15; }
__host__ __device__ inline U second_offset(U layout) { return layout >> 28; }
__host__ __device__ inline U local_type(Image x, const Item &f, U i) { return x.p[f.types + i]; }
__host__ __device__ inline const Field &field(Image x, const Item &f, U i) {
    return ((const Field *)(x.p + f.types + f.locals))[i];
}
__host__ __device__ inline bool scalar(U n) { return n == 1 || n == 2 || n == 4 || n == 8; }
__host__ __device__ inline U parts(U n) {
    if (n <= 8 && (scalar(n) || !n))
        return n != 0;
    if (n > 64 || n % 8)
        return 9; // wider than the register staging area
    return n / 8;
}

__host__ __device__ inline const char *memory_error(Image x, const Item &f) {
    // Keep every relative branch within the signed 26-bit AArch64 word range.
    if (f.count > ((1u << 25) - 1) / 192)
        return "memory branch range";
    bool typed = x.h().magic == Typed;
    U bound = 16;
    for (U i = 0; i < f.locals; ++i) {
        U t = local_type(x, f, i), n = size_of(t), a = alignment_of(t);
        if (!a || a > 16 || (a & (a - 1)) || n > 64)
            return "bad local layout";
        bound += n + a - 1;
        if (i <= f.argc) {
            U l = first_size(t), h = second_size(t), off = second_offset(t);
            // rustc_abi::scalar_pair on AArch64: GPR scalar size equals
            // alignment. The second component and final size include padding.
            U pair_align = l > h ? l : h;
            if ((n && !scalar(l)) || (h ? !scalar(h) || off != pair_align || n != 2 * pair_align
                                         : l != n || off != 0))
                return "bad register ABI";
        }
    }
    if (bound > (typed ? 32768 : 4080))
        return "memory frame limit";
    const char *bad = nullptr;
    auto operand = [&](const Arg &a) {
        U n = bytes(a);
        // A dereference has no enclosing local to bound its projections.
        // Bound it before checking fields used as LDUR/STUR byte offsets.
        if (n > 64)
            return bad = "oversized memory operand", ~0u;
        if (a.tag == 1) {
            if (n > 8 || (n < 8 && ((Wide(a.b) << 32 | a.a) >> (8 * n))))
                return bad = "noncanonical literal", ~0u;
        } else if (a.tag == 2) {
            if (n != 16 || a.a >= x.h().items || x.item(a.a).kind != 2)
                return bad = "bad slice literal", ~0u;
        } else if (typed && a.tag == 10) {
            // All four payload words encode the u128 literal.
        } else if (typed && a.tag == 11) {
            if (n != 8 || a.a >= x.h().items || x.item(a.a).kind != 2)
                return bad = "bad static address", ~0u;
        } else if (typed && a.tag == 12) {
            if (parts(n)>8) return bad="unsupported value size", ~0u;
        } else {
            if ((a.tag != 8 && a.tag != 9) || a.a >= f.locals || a.c > f.locals ||
                (a.c && (!(a.d >> 16) || size_of(local_type(x, f, a.c - 1)) != 8)))
                return bad = "bad place", ~0u;
            U storage = size_of(local_type(x, f, a.a));
            if (a.tag == 8 && a.c &&
                (a.a <= f.argc || (local_type(x, f, a.a) >> 16) != (a.d >> 16) ||
                 !n || n > (a.d >> 16) || (a.d >> 16) > storage))
                return bad = "indexed non-array", ~0u;
            if (a.tag == 8 ? Wide(a.b) + n > storage : storage < 8)
                return bad = "bad place width", ~0u;
        }
        return n;
    };
    U block = 0;
    for (U pc = 0; pc < f.count; ++pc) {
        auto &s = x.ins(f, pc);
        auto &a = s.args[0], &b = s.args[1], &dst = s.args[2];
        if (!s.op || s.op > Panic || ((s.op == Div || s.op == Rem) && s.width == Reciprocal))
            return bad ? bad : "bad memory operation";
        if (s.op < Return || (s.op >= Aggregate && s.op <= Metadata)) {
            U n = operand(dst);
            if (dst.tag < 8 || dst.tag > 9)
                return bad ? bad : "non-place destination";
            if (s.op == Aggregate) {
                if (s.width > 8 || Wide(s.aux) + s.width > (f.blocks - f.types - f.locals) / 6)
                    return bad ? bad : "bad field list";
                U registers = 0;
                for (U i = 0; i < s.width; ++i) {
                    auto &p = field(x, f, s.aux + i);
                    U size = operand(p.value);
                    if (!size || Wide(p.offset) + size > n)
                        return bad ? bad : "bad field size";
                    registers += parts(size);
                }
                if (registers > 8)
                    return bad ? bad : "aggregate register limit";
            } else if (s.op == Copy) {
                U source = operand(a);
                if (parts(n)>8) return bad ? bad : "unsupported value size";
                if (source < n && !(scalar(source) && (scalar(n) || (typed && n == 16))))
                    return bad ? bad : "bad widening";
            } else if (s.op == Address) {
                operand(a);
                if (a.tag < 8 || a.tag > 9 || n != 8)
                    return bad ? bad : "bad address";
            } else if (s.op == Metadata) {
                if (operand(a) != 16 || n != 8)
                    return bad ? bad : "bad metadata";
            } else if (typed && s.aux == 128 && s.op != Offset) {
                U rhs = operand(b);
                bool cmp = s.op == Eq || s.op == Ne;
                if (operand(a) != 16 || (!cmp && !(s.op >= And && s.op <= Shl)) ||
                    (rhs != 16 && !(s.op == Shl && scalar(rhs))) || n != (cmp ? 1 : 16))
                    return bad ? bad : "bad wide operation";
            } else {
                // Option's null niche lowers to a pointer != 0 with an isize result.
                bool niche = typed && s.op == Ne && b.tag == 1 && !b.a && !b.b && n == 8;
                if (!scalar(operand(a)) || !scalar(operand(b)) || !scalar(n) ||
                    (s.op != Offset &&
                     (s.aux != 8 * bytes(a) || (s.op != Shl && s.op != Shr && bytes(a) != bytes(b)) ||
                      n != (s.op >= Eq && !niche ? 1u : bytes(a)))))
                    return bad ? bad : "bad arithmetic width";
            }
            continue;
        }
        if (++block > f.nblocks || (block == f.nblocks ? f.count : x.p[f.blocks + block]) != pc + 1)
            return bad ? bad : "bad memory block";
        if ((s.op == Goto || s.op == Branch || s.op == Call || s.op == Assert) &&
            s.aux >= f.nblocks)
            return bad ? bad : "bad memory successor";
        if (s.op == Branch && (s.other >= f.nblocks || !scalar(operand(a)) || !scalar(operand(b))))
            return bad ? bad : "bad memory branch";
        if (s.op == Call) {
            if (s.width > 3 || s.other >= x.h().items || s.dst >= f.locals)
                return bad ? bad : "bad memory call";
            auto &g = x.item(s.other);
            if (g.kind != 1 || g.argc != s.width || Wide(g.types) + g.argc >= x.h().words ||
                size_of(local_type(x, g, 0)) != size_of(local_type(x, f, s.dst)))
                return bad ? bad : "bad return ABI";
            for (U i = 0; i < s.width; ++i)
                if (operand(s.args[i]) != size_of(local_type(x, g, i + 1)))
                    return bad ? bad : "bad parameter ABI";
        }
        if (s.op == Assert || s.op == Panic) {
            if (s.dst >= x.h().items || x.item(s.dst).kind != 2 || s.width >= x.h().items ||
                x.item(s.width).kind != 3)
                return bad ? bad : "bad panic location or import";
            U role = s.op == Panic ? 2 : (!b.tag && !dst.tag ? 1 : 3);
            if (x.item(s.width).argc != role)
                return "panic argument contract";
            if (s.op == Assert
                    ? (s.other > 1 || operand(a) != 1 ||
                       (!(typed && !b.tag && !dst.tag) && (operand(b) != 8 || operand(dst) != 8)))
                    : operand(a) != 16)
                return bad ? bad : "bad panic operands";
        }
    }
    if (block != f.nblocks)
        return bad ? bad : "missing memory terminator";
    return bad;
}

inline void validate_memory(Image x, const Item &f) {
    if (const char *problem = memory_error(x, f)) fail(problem);
}
