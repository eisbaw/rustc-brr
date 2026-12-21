#pragma once
#include "../device-ssa/policy.hpp"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include <stdexcept>

using U = uint32_t;
using Wide = uint64_t;
struct Arg {
    U tag, a, b, c, d;
};
constexpr U Stock = 0x31555047u, Early = 0x32555047u;
enum Op : U {
    Dead = 0,
    Copy = 1,
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    And,
    Or,
    Xor,
    Shl,
    Shr,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    Return,
    Goto,
    Branch,
    Call,
    Assert,
    Unreachable
};
// GPU7 opcodes are also consumed by the device unwind writer.
namespace wide {
enum : U {
    Discriminant = 29,
    Unsize,
    Not,
    CheckedAdd,
    Zero,
    Switch,
    Check,
    Drop,
    Distance,
    CompareBytes,
    ExactDiv,
    Minimum,
    Invoke,
    Resume,
    Entry,
    Forward,
    Subslice,
    CheckedMul,
    MoveBytes,
    FillBytes,
    SaturatingAdd,
    SliceSize,
    SaturatingSub,
    ArithmeticOffset,
    Popcount,
    LeadingZeros,
    TrailingZeros,
    FunnelLeft,
    ExtractLane,
    SplatByte,
    EqualBytes,
    OrBytes,
    SignedGeBytes,
    SignedLtBytes
};
}
struct Ins {
    U op, dst, width, aux, other;
    Arg args[3];
};
struct Item {
    U kind, name, length, visibility, body, count;
    U first, locals, argc, blocks, nblocks, types;
};
struct Header {
    U magic, words, items, ops, cgus, globals;
};
static_assert(sizeof(Ins) == 80 && sizeof(Item) == 48 && sizeof(Header) == 24);
// Optional alternative addressing for one complete GPU7 function per block.
// Only the layout screen changes Image. The wire format always uses indices.
struct FunctionPointers {
    const Item *owner;
    Ins *instructions;
    const U *blocks;
    const U *types;
};
struct Image {
    const U *p;
    const unsigned long long *error = nullptr;
    U *fragment_overflow = nullptr;
    U policy = 0;
    ssa::Counts *stats = nullptr;
#ifdef GPU7_LAYOUT_SCREEN
    FunctionPointers bound{};
#endif
    __host__ __device__ const U *block_map(const Item &f) const {
#ifdef GPU7_LAYOUT_SCREEN
        if (&f == bound.owner) return bound.blocks;
#endif
        return p + f.blocks;
    }
    __host__ __device__ const U *layouts(const Item &f) const {
#ifdef GPU7_LAYOUT_SCREEN
        if (&f == bound.owner) return bound.types;
#endif
        return p + f.types;
    }
    __device__ Ins *rewrite(U *words, const Item &f) const {
#ifdef GPU7_LAYOUT_SCREEN
        if (&f == bound.owner) return bound.instructions;
#endif
        return reinterpret_cast<Ins *>(words + f.body);
    }
    __host__ __device__ bool unwind() const { return h().magic == 0x37555047 && (h().cgus >> 31); }
    __host__ __device__ U slots() const { return h().items > 512 ? 1024 : 512; }
    __host__ __device__ U runtime(U i) const { return p[6 + slots() * 13 + i]; }
    __device__ bool rejected() const { return error && *error != ~0ull; }
    __host__ __device__ const Header &h() const { return *(const Header *)p; }
    __host__ __device__ const Item &item(U id) const { return ((const Item *)(p + 6))[id]; }
    __host__ __device__ const Ins &ins(const Item &d, U pc) const {
#ifdef GPU7_LAYOUT_SCREEN
        if (&d == bound.owner) return bound.instructions[pc];
#endif
        return ((const Ins *)(p + d.body))[pc];
    }
};
[[noreturn]] inline void fail(const char *reason) {
    throw std::runtime_error(reason);
}
inline bool width(U w) { return w == 1 || w == 8 || w == 16 || w == 32 || w == 64 || w == 128; }
inline void validate_call(Image x, const Item &caller, const Ins &s) {
    // A forward target may not yet have passed the main shape check.
    if (s.width > 3 || s.other >= x.h().items)
        fail("bad call");
    const auto &callee = x.item(s.other);
    if (callee.kind != 1 || callee.argc != s.width ||
        Wide(callee.types) + callee.argc >= x.h().words ||
        x.p[callee.types] != x.p[caller.types + s.dst])
        fail("bad call return ABI");
    for (U i = 0; i < s.width; ++i) {
        const auto &a = s.args[i];
        U w = x.p[callee.types + i + 1];
        if (!width(w) || w > 64 ||
            (a.tag == 0 && x.p[caller.types + a.a] != w) ||
            (a.tag == 3 && w != 8) ||
            (a.tag == 1 && (a.c || a.d || (w < 64 && ((Wide(a.b) << 32 | a.a) >> w)))))
            fail("bad call parameter ABI");
    }
}
#include "../whole-memory/image.hpp"
// The local compiler owns type and alias checking. Validate all wire ranges before upload.
inline size_t validate(Image x, size_t len) {
    if (len < 6)
        fail("short header");
    const auto &h = x.h();
    if ((h.magic != Stock && h.magic != Early && !memory_mode(h.magic)) || h.words != len || !h.items || h.items > 8192 ||
        !h.cgus || !h.ops || h.globals > h.items || len < 6 + 12 * h.items)
        fail("bad header");
    size_t cursor = 6 + 12 * h.items, ops = 0;
    for (U i = 0; i < h.items; i++) {
        auto &d = x.item(i);
        if (d.name != cursor || d.length < 2 || d.length > (len - cursor) * 4 || d.visibility > 3 ||
            (reinterpret_cast<const char *>(x.p + cursor))[d.length - 1])
            fail("bad symbol");
        cursor += (Wide(d.length) + 3) / 4;
        if (d.kind == 3 && memory_mode(h.magic)) {
            if (i < h.globals || d.count || d.first != 1) fail("bad import");
            continue;
        }
        if (d.kind == 2) {
            if (d.locals && (!memory_mode(h.magic) || d.locals > h.items ||
                             x.item(d.locals - 1).kind != 2 || Wide(d.argc) + 8 > d.count))
                fail("bad data relocation");
            if (d.body != cursor || !d.count || !d.first || d.first > 4096 ||
                (d.first & (d.first - 1)) || i >= h.globals)
                fail("bad constant");
            cursor += (Wide(d.count) + 3) / 4;
            if (cursor > len)
                fail("truncated static");
            continue;
        }
        if (d.kind != 1 || d.first != ops || d.types != cursor || d.locals <= d.argc ||
            d.argc > 3 || d.locals > (memory_mode(h.magic) ? 1024 : 250) ||
            d.blocks < cursor + d.locals || (d.blocks - cursor - d.locals) % 6 ||
            (!memory_mode(h.magic) && d.blocks != cursor + d.locals) || !d.nblocks ||
            d.nblocks > d.count || d.body != Wide(d.blocks) + d.nblocks ||
            d.body + 20ull * d.count > len || x.p[d.blocks] != 0)
            fail("bad function shape");
        cursor = d.body + 20ull * d.count;
        ops += d.count;
        if (memory_mode(h.magic)) {
            validate_memory(x, d);
            continue;
        }
        for (U l = 0; l < d.locals; l++)
            if (!width(x.p[d.types + l]) || (l <= d.argc && x.p[d.types + l] > 64))
                fail("invalid local type");
        U bb = 0;
        for (U pc = 0; pc < d.count; pc++) {
            const auto &s = x.ins(d, pc);
            if (!s.op || s.op > Unreachable ||
                (s.op == Assert && (h.magic != Early || s.other > 1)) || s.dst >= d.locals)
                fail("invalid operation");
            if (s.op < Return && (!width(s.width) || s.width != x.p[d.types + s.dst]))
                fail("invalid width");
            if (s.op > Copy && s.op < Return && !width(s.aux))
                fail("invalid source width");
            if (s.op > Copy && s.op < Return && s.aux == 128 && !(s.op >= And && s.op <= Shl) &&
                s.op != Eq && s.op != Ne)
                fail("unsupported wide operation");
            if (s.op > Copy && s.op < Return &&
                ((s.op < Eq && s.width != s.aux) || (s.op >= Eq && s.width == 128) ||
                 ((s.op == Shl || s.op == Shr) && s.aux == 1)))
                fail("incompatible operation widths");
            if ((s.op >= Goto && s.aux >= d.nblocks) || (s.op == Branch && s.other >= d.nblocks))
                fail("bad successor");
            if (s.op >= Return) {
                if (++bb > d.nblocks || (bb == d.nblocks ? d.count : x.p[d.blocks + bb]) != pc + 1)
                    fail("bad block");
            }
            for (const Arg &a : s.args) {
                if (s.op == Call && (a.tag == 2 || a.tag > 3))
                    fail("non-scalar call argument");
                if (a.tag > 7 || (a.tag == 2 ? (a.a >= h.items || x.item(a.a).kind != 2)
                                             : a.tag != 1 && (a.a >= d.locals ||
                                                              (a.tag == 4 && a.b >= d.locals))))
                    fail("bad operand");
                if ((a.tag == 6 && (s.op != Copy || s.width != 64 || x.p[d.types + a.a] != 128)) ||
                    (a.tag == 7 && (s.op != Copy || s.width != 128 || x.p[d.types + a.a] != 64)))
                    fail("bad slice operand");
            }
            if (s.op == Call)
                validate_call(x, d, s);
        }
        if (bb != d.nblocks)
            fail("missing terminator");
    }
    if (cursor != len || ops != h.ops)
        fail("inconsistent image length");
    // Bounds for code, symbols, alignment, data, strings and relocations.
    // Include a CIE, per-function FDE, PREL32 and up to one epilogue per op.
    size_t unwind = h.magic == Typed ? 256 * h.items + 128 * ops : 0;
    return 8192 + len * 4 + h.items * size_t(4096 + 128) + unwind +
           ops * (memory_mode(h.magic) ? 768 + 16 * 24 : 192 + 6 * 24);
}
inline Wide digest(const void *ptr, size_t n) {
    const auto *p = (const unsigned char *)ptr;
    Wide h = 0xcbf29ce484222325ULL;
    for (size_t i = 0; i < n; ++i)
        h = (h ^ p[i]) * 0x100000001b3ULL;
    return h;
}
