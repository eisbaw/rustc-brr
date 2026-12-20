#pragma once
#include <cstdint>
#include <cstring>

// GPU1: offsets are in 32-bit words. Local and block indices are per definition.
// The fork is the producer. No Rust pointers, discriminants or struct layout cross.
using U = uint32_t;
using Wide = uint64_t;
constexpr U MaxDefs = 16, MaxInstances = MaxDefs * 2, MaxOps = 256, MaxLocals = 32;
constexpr U MaxWords = 4 + MaxDefs * (16 + MaxLocals + MaxOps * (1 + 15));
enum Type : U { Unit, Uint, Bool, Param };
enum Op : U { Dead, Copy, Add, Sub, Lt, Gt, Jump, Branch, Call, Return };
struct Operand { U literal, low, high; };
struct Ins {
    U op, dst, next, other, argc, subst;
    Operand src[3];
};
struct Def {
    char name[32];
    U argc, generic, locals, types, blocks, starts, instructions, count;
};
static_assert(sizeof(Def) == 16 * sizeof(U) && sizeof(Ins) == 15 * sizeof(U));

#ifdef __CUDACC__
#define DEVICE __device__
#else
#define DEVICE
#endif

struct Program {
    const U *words;
    DEVICE const Def &def(U id) const {
        return reinterpret_cast<const Def *>(words + 4)[id];
    }
    DEVICE const Ins &at(const Def &d, U pc) const {
        return reinterpret_cast<const Ins *>(words + d.instructions)[pc];
    }
    DEVICE U start(const Def &d, U bb) const { return words[d.starts + bb]; }
};

// Validate indices and instruction boundaries once before launching kernels.
inline bool valid(const U *p, U length) {
    if (length < 4 || p[0] != 0x31555047 || p[1] != length || p[2] > MaxDefs ||
        p[3] >= p[2] || length < 4 + p[2] * 16) return false;
    auto defs = reinterpret_cast<const Def *>(p + 4);
    U cursor = 4 + p[2] * 16;
    for (U id = 0; id < p[2]; ++id) {
        const Def &d = defs[id];
        if (!d.name[0] || d.name[31] || d.argc > 3 || d.generic > 1 ||
            d.locals <= d.argc || d.locals > MaxLocals || !d.blocks || d.blocks > d.count ||
            d.count > MaxOps || d.types != cursor || d.starts != cursor + d.locals ||
            d.instructions != d.starts + d.blocks) return false;
        cursor = d.instructions + 15 * d.count;
        if (cursor > length || p[d.starts]) return false;
        for (U i = 0; i < d.locals; ++i)
            if (p[d.types + i] > (d.generic ? Param : Bool)) return false;
        for (U bb = 0; bb < d.blocks; ++bb) {
            U begin = p[d.starts + bb];
            U end = bb + 1 == d.blocks ? d.count : p[d.starts + bb + 1];
            if (begin >= end || end > d.count) return false;
            for (U pc = begin; pc < end; ++pc) {
                const auto &s = reinterpret_cast<const Ins *>(p + d.instructions)[pc];
                if (!s.op || s.op > Return || s.dst >= d.locals ||
                    (s.op >= Jump) != (pc + 1 == end) || s.next >= d.blocks ||
                    (s.op == Branch && s.other >= d.blocks)) return false;
                for (auto v : s.src)
                    if (v.literal > 1 || (!v.literal && v.low >= d.locals)) return false;
                if (s.op == Call && (s.other >= p[2] || s.argc > 3 ||
                    defs[s.other].argc != s.argc || defs[s.other].generic != (s.subst != Unit) ||
                    s.subst > (d.generic ? Param : Bool))) return false;
            }
        }
    }
    return cursor == length && !defs[p[3]].generic;
}
