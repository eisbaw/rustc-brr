#pragma once
#include "../whole-memory/select.hpp"
#include <algorithm>

namespace wide {
constexpr U Indirect = 65535;
__host__ __device__ inline const Field &part(Image x, U at, U i) {
    return reinterpret_cast<const Field *>(x.p + at)[i];
}
__host__ __device__ inline bool intrinsic(U op) {
    return (op >= Distance && op <= Minimum) || op == MoveBytes || op == FillBytes ||
           (op >= SaturatingAdd && op <= SignedLtBytes);
}

// Trusted compiler supplies semantic facts. Check shapes and all indices
// before launching any kernels, including variable-size side tables.
[[noreturn]] __host__ __device__ inline void fail(const char *reason) {
#ifdef __CUDA_ARCH__
    // Only the trusted device compiler creates these images. Corruption
    // invalidates the batch, including any subsequently queued kernels.
    printf("invalid device rustc output: %s\n", reason);
    asm volatile("trap;");
    __builtin_unreachable();
#else
    ::fail(reason);
#endif
}

__host__ __device__ inline size_t validate(Image x) {
    auto h = x.h();
    const U start = 6 + x.slots() * 13 + (x.unwind() ? 3 : 0);
    if (!h.items || h.items > 1024 || h.words < start || !h.ops || !h.cgus || h.globals > h.items)
        fail("wide envelope");
    // MIR words are rewritten in place. No other function, block map,
    // symbol or variable-length descriptor may alias mutable storage.
    struct Extent { U begin, end; } bodies[1024];
    U nbody = 0;
    for (U i = 0; i < h.items; ++i) {
        auto &f = x.item(i);
        if (f.kind != 1)
            continue;
        if (f.body < start || f.body + 20ull * f.count > h.words ||
            (nbody && bodies[nbody - 1].end > f.body))
            fail("wide body extent");
        bodies[nbody++] = {f.body, f.body + 20 * f.count};
    }
    auto range = [&](U at, Wide n) {
        if (at < start || at + n > h.words)
            fail("wide image index");
        U lo = 0, hi = nbody;
        while (lo < hi) {
            U mid = (lo + hi) / 2;
            if (bodies[mid].end <= at)
                lo = mid + 1;
            else
                hi = mid;
        }
        if (n && lo < nbody && bodies[lo].begin < at + n)
            fail("wide mutable alias");
    };
    auto key = [&](U i) {
        if (i >= h.items || wide_symbol(x, i) >= h.items)
            fail("wide symbol");
        return wide_symbol(x, i);
    };
    bool used[1024]{};
    for (U i = 0; i < h.items; ++i) {
        U slot = key(i);
        if (used[slot]) fail("duplicate wide symbol");
        used[slot] = true;
    }
    if (x.unwind()) {
        auto &personality = x.item(key(x.runtime(0)));
        auto &lsda = x.item(key(x.runtime(1)));
        if (personality.kind != 2 || personality.count != 8 || lsda.kind != 2 || lsda.count ||
            x.item(key(x.runtime(2))).kind != 3)
            fail("exception metadata");
    }
    Wide ops = 0, extra = 0;
    for (U i = 0; i < h.items; i++) {
        key(i);
        auto &f = x.item(i);
        range(f.name, (Wide(f.length) + 3) / 4);
        if (f.length < 2 || reinterpret_cast<const char *>(x.p + f.name)[f.length - 1] ||
            f.visibility > 3)
            fail("wide symbol name");
        extra += f.length;
        if (f.kind == 3) {
            if (f.locals > 1 || f.count || f.first != 1 || i < h.globals)
                fail("wide import");
            continue;
        }
        if (f.kind == 2) {
            range(f.body, (Wide(f.count) + 3) / 4);
            range(f.argc, 4ull * f.locals);
            if (!f.first || f.first > 4096 || (f.first & (f.first - 1)) || i >= h.globals)
                fail("wide data descriptor");
            for (U j = 0; j < f.locals; ++j) {
                auto p = x.p + f.argc + 4 * j;
                if (Wide(p[0]) + 8 > f.count)
                    fail("wide data relocation");
                key(p[1]);
            }
            extra += Wide(f.count) + f.locals * 24ull;
            continue;
        }
        if (f.kind != 1 || f.first != ops || !f.count || !f.locals || f.locals > 1024 ||
            !f.nblocks || f.nblocks > 1024 || f.nblocks > f.count)
            fail("wide function");
        ops += f.count;
        range(f.types, f.locals + 2);
        range(f.blocks, f.nblocks);
        U space = 0;
        for (U j = 0; j < f.locals; j++) {
            U t = local_type(x, f, j), a = alignment_of(t);
            if (!a || a > 16 || (a & (a - 1)) || size_of(t) > 8192)
                fail("wide layout");
            space += size_of(t) + a;
        }
        if (space > 32768)
            fail("wide frame");
        auto operand = [&](Arg a) {
            if (bytes(a) > 128)
                fail("wide operand");
            switch (a.tag) {
            case 0:
                if (a.a || a.b || a.c || a.d)
                    fail("wide sentinel");
                break;
            case 1:
                if (bytes(a) > 8)
                    fail("wide literal width");
                break;
            case 2:
            case 3:
                key(a.a);
                break;
            case 4: {
                const auto &tls = x.item(key(a.a));
                if (tls.kind != 3 || !tls.locals || bytes(a) != 8 || a.b || a.c)
                    fail("wide TLS");
                break;
            }
            case 8:
            case 9:
                if (a.a >= f.locals || a.c > f.locals)
                    fail("wide place");
                break;
            default:
                fail("wide tag");
            }
        };
        auto place = [](Arg a) {
            if (a.tag != 8 && a.tag != 9)
                fail("wide place required");
        };
        auto abi_parts = [](U abi, U size) {
            if (!abi) return 0u; // ignored ZST or uninhabited
            if (abi == Indirect) return 1u;
            U lo = abi & 255, hi = (abi >> 8) & 15, offset = (abi >> 12) & 15;
            if ((abi > 65535 && abi != 0x10001 && abi != 0x20008 &&
                 !(abi >> 16 == 4 && hi == 1)) || !scalar(lo) || lo > size ||
                (hi ? (!scalar(hi) || offset < lo || offset + hi > size) : offset != 0))
                fail("wide register ABI");
            return hi ? 2u : 1u;
        };
        abi_parts(x.p[f.types + f.locals], size_of(local_type(x, f, 0)));
        auto fields = [&](U at, U count, bool incoming = false, bool arguments = false) {
            if (count > 16)
                fail("wide argument count");
            range(at, 6ull * count);
            U used_regs = 0, simd_regs = 0;
            for (U k = 0; k < count; k++) {
                auto v = part(x, at, k);
                operand(v.value);
                if ((incoming || arguments) && (v.offset == 0x20008
                        ? (simd_regs += abi_parts(v.offset, bytes(v.value))) > 8
                        : (used_regs += abi_parts(v.offset, bytes(v.value))) > 10 ||
                              (used_regs > 8 && v.offset == Indirect)))
                    fail("wide register count");
                if (incoming && v.offset)
                    place(v.value);
            }
        };
        fields(x.p[f.types + f.locals + 1], f.argc, true);
        auto block = [&](U j) {
            if (j >= f.nblocks)
                fail("wide CFG edge");
        };
        for (U j = 0; j < f.nblocks; j++) {
            U pc = x.p[f.blocks + j];
            if (pc >= f.count || (!j ? pc != 0 : pc <= x.p[f.blocks + j - 1]))
                fail("wide block order");
        }
        for (U j = 0; j < f.count; j++) {
            auto &s = x.ins(f, j);
            if (!s.op || s.op > SignedLtBytes || s.op == Call || s.op == Assert || s.op == Branch ||
                s.op == Panic)
                fail("wide operation");
            bool large_copy = s.op == Copy && bytes(s.args[2]) > 128;
            if (large_copy && (bytes(s.args[0]) != bytes(s.args[2]) ||
                               bytes(s.args[2]) > 8192 ||
                               (s.args[0].tag != 3 && s.args[0].tag != 8 && s.args[0].tag != 9)))
                fail("wide copy width");
            if ((s.op == Address || large_copy) && bytes(s.args[0]) > 128) {
                Arg base = s.args[0];
                base.d &= ~65535u;
                operand(base);
            } else
                operand(s.args[0]);
            if (s.op == Drop) {
                auto reserved = s.args[1];
                if (reserved.tag || reserved.a || reserved.b || reserved.c)
                    fail("wide drop reserved fields");
            } else if (s.op != Check && s.op != Invoke) {
                operand(s.args[1]);
            }
            auto dst = s.args[2];
            if (large_copy)
                dst.d &= ~65535u;
            operand(dst);
            if (s.op == Copy) {
                // Validate the unmasked byte count, including bulk copies.
                // Indirect and dynamic-index extents still rely on rustc.
                U width = bytes(s.args[2]);
                if (width && !scalar(width) && s.args[0].tag != 1 && s.args[0].tag != 2 &&
                    width != bytes(s.args[0]))
                    fail("wide copy width");
                auto extent = [&](Arg a) {
                    Wide end = Wide(a.b) + bytes(a);
                    if (a.tag == 8 && end > size_of(local_type(x, f, a.a)))
                        fail("wide local copy extent");
                    if (a.tag == 3) {
                        auto &data = x.item(key(a.a));
                        if (data.kind != 2 || end > data.count)
                            fail("wide constant copy extent");
                    }
                };
                extent(s.args[0]);
                extent(s.args[2]);
            }
            if (s.op == Address || s.op == Drop || s.op == Discriminant)
                place(s.args[0]);
            bool copy_statement = s.op == MoveBytes && s.aux == ~0u;
            if (copy_statement) {
                if (s.args[2].tag)
                    fail("wide copy statement destination");
            } else if (s.op < Return || (s.op >= Aggregate && s.op <= Zero) ||
                       (s.op >= Distance && s.op <= Invoke) || s.op >= Subslice)
                place(s.args[2]);
            if ((s.op == CheckedAdd || s.op == CheckedMul) && s.other >= bytes(s.args[2]))
                fail("wide overflow flag");
            if (s.op == Aggregate) {
                fields(s.aux, s.width);
                U total = 0;
                for (U k = 0; k < s.width; k++) {
                    auto v = part(x, s.aux, k);
                    total += bytes(v.value);
                    if (Wide(v.offset) + bytes(v.value) > bytes(s.args[2]) || total > 128)
                        fail("wide aggregate bounds");
                }
            }
            if (s.op == Discriminant || (s.op == Aggregate && s.other)) {
                U at = s.op == Discriminant ? s.aux : s.other;
                range(at, 8);
                if (x.p[at] > 2 || (x.p[at] && (!scalar(x.p[at + 2]) ||
                                                Wide(x.p[at + 1]) + x.p[at + 2] >
                                                    bytes(s.args[s.op == Discriminant ? 0 : 2]))))
                    fail("wide tag layout");
            }
            if (s.op == Subslice && (bytes(s.args[0]) != 16 || bytes(s.args[2]) != 16))
                fail("wide subslice extent");
            if (s.op == CheckedMul && (bytes(s.args[0]) != bytes(s.args[1]) ||
                                       s.aux != 8 * bytes(s.args[0]) || !scalar(bytes(s.args[0]))))
                fail("wide multiply type");
            if (s.op == Entry || s.op == Forward || s.op == Resume) {
                if (!x.unwind())
                    fail("missing runtime");
                if (s.op == Entry && x.item(key(s.width)).kind != 1)
                    fail("bad main");
                if ((s.op != Forward || s.other != ~0u) && x.item(key(s.other)).kind == 2)
                    fail("bad runtime call");
            }
            if (s.op == Goto || (s.op >= Switch && s.op <= Invoke) || intrinsic(s.op)) {
                if (!copy_statement && (s.op != Invoke || s.aux != ~0u))
                    block(s.aux);
            }
            if (s.op == Switch) {
                if (s.width > 32)
                    fail("wide switch");
                range(s.other, 3ull * s.width);
                for (U k = 0; k < s.width; k++)
                    block(x.p[s.other + 3 * k + 2]);
            }
            if (s.op == Check || s.op == Invoke || s.op == Drop) {
                U unwind = s.args[1].d;
                if (unwind && !x.unwind())
                    fail("unexpected cleanup");
                if (unwind && unwind != ~0u) {
                    if (!(unwind >> 31))
                        block(unwind - 1);
                    else if (x.item(key(unwind & 0x7fffffff)).kind != 3)
                        fail("wide ABI panic handler");
                }
                if (s.op == Invoke && s.other == ~0u) {
                    U slot = s.args[1].a;
                    if (slot ? (slot < 3 || slot > 4095 || bytes(s.args[0]) != 16 || !s.width)
                             : bytes(s.args[0]) != 8)
                        fail("indirect call type");
                } else if (x.item(key(s.other)).kind == 2)
                    fail("wide target");
                if (s.op != Drop) {
                    if (s.op == Invoke)
                        abi_parts(s.dst, bytes(s.args[2]));
                    fields(s.args[1].tag, s.width, false, true);
                    for (U k = 0; k < s.width; k++) {
                        auto v = part(x, s.args[1].tag, k);
                        if (!k && s.op == Invoke && s.other == ~0u && s.args[1].a) {
                            auto a = s.args[0], b = v.value;
                            if (v.offset != 8 || a.tag != b.tag || a.a != b.a || a.b != b.b ||
                                a.c != b.c || a.d != b.d)
                                fail("virtual receiver ABI");
                        }
                        if (v.offset == Indirect &&
                            (s.op == Check ||
                             (v.value.tag != 3 && v.value.tag != 8 && v.value.tag != 9)))
                            fail("wide indirect argument");
                    }
                }
            }
            if (intrinsic(s.op)) {
                bool memory = s.op == MoveBytes || s.op == FillBytes;
                bool bits = s.op >= Popcount && s.op <= TrailingZeros;
                bool one = s.op == SliceSize || bits || s.op == SplatByte;
                bool three = s.op == CompareBytes || memory || s.op == FunnelLeft;
                if (s.width != (one ? 1 : three ? 3 : 2))
                    fail("wide intrinsic");
                fields(s.other, s.width);
                auto width = [&](U k) { return bytes(part(x, s.other, k).value); };
                if (bits && ((width(0) != 8 && width(0) != 4) || bytes(s.args[2]) != 4))
                    fail("wide bit count");
                if ((s.op >= ArithmeticOffset && !bits) &&
                    (bytes(s.args[2]) != 8 || width(0) != (s.op == SplatByte ? 1 : 8) ||
                     (!one && width(1) != (s.op == ExtractLane ? 4 : 8)) ||
                     (s.op == FunnelLeft && width(2) != 4)))
                    fail("wide bit operation");
                if (s.op == SliceSize && (bytes(s.args[2]) != 8 || bytes(part(x, s.other, 0).value)!=16))
                    fail("wide slice size");
                if ((s.op == SaturatingAdd || s.op == SaturatingSub) &&
                    (bytes(s.args[2]) != 8 || bytes(part(x, s.other, 0).value) != 8 ||
                     bytes(part(x, s.other, 1).value) != 8))
                    fail("wide saturating add");
                if (memory) {
                    if (s.dst > 128 || bytes(s.args[2]) || bytes(part(x, s.other, 0).value) != 8 ||
                        bytes(part(x, s.other, 1).value) != (s.op == MoveBytes ? 8 : 1) ||
                        bytes(part(x, s.other, 2).value) != 8)
                        fail("wide memory intrinsic");
                }
            }
        }
    }
    if (ops != h.ops || ops > 120000 || extra > 64ull * 1024 * 1024)
        fail("wide capacity");
    return (extra + 8192 + h.items * 4608 + ops * (1024 + 16 * 24 + 128) + 7) & ~7ull;
}
} // namespace wide
