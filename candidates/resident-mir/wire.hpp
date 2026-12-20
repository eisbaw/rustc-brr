#pragma once
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <vector>

// GPU5: word 3 counts leading exports, word 4 encodes 0/1/2/3/s/z; offsets are in 32-bit words. Local and block indices are per definition.
// The fork is the producer. No Rust pointers, discriminants or struct layout cross.
using U = uint32_t;
using Wide = uint64_t;
constexpr U MaxDefs = 4112, MaxInstances = 4224, MaxOps = 256, MaxLocals = 32;
constexpr U HeaderWords = 5;
constexpr U MaxWords = 4 * 1024 * 1024;
enum Type : U { Unit, Uint, Bool, Param, Char, Byte };
enum Op : U { Dead, Copy, Add, Sub, Lt, Gt, Le, Ge, Eq, Ne, Jump, Branch, Call, Return };
struct Operand { U literal, low, high; };
struct Ins {
    U op, dst, next, other, argc, subst;
    Operand src[3];
};
struct Def {
    U name; // word offset of a bounded NUL-terminated symbol
    U argc, generic, locals, types, blocks, starts, instructions, count;
};
static_assert(sizeof(Def) == 9 * sizeof(U) && sizeof(Ins) == 15 * sizeof(U));

#ifdef __CUDACC__
#define DEVICE __device__
#else
#define DEVICE
#endif

struct Program {
    const U *words;
    DEVICE const Def &def(U id) const {
        return reinterpret_cast<const Def *>(words + HeaderWords)[id];
    }
    DEVICE const char *name(const Def &d) const { return reinterpret_cast<const char *>(words + d.name); }
    DEVICE const Ins &at(const Def &d, U pc) const {
        return reinterpret_cast<const Ins *>(words + d.instructions)[pc];
    }
    DEVICE U start(const Def &d, U bb) const { return words[d.starts + bb]; }
};

// Validate indices and instruction boundaries once before launching kernels.
inline bool valid(const U *p, U length) {
    if (length < HeaderWords || p[0] != 0x35555047 || p[4] > 5 || p[1] != length || p[2] > MaxDefs ||
        !p[3] || p[3] > p[2] || length < HeaderWords + p[2] * 9) return false;
    auto defs = reinterpret_cast<const Def *>(p + HeaderWords);
    U capacity = p[2];
    U cursor = HeaderWords + p[2] * 9;
    for (U id = 0; id < p[2]; ++id) {
        const Def &d = defs[id];
        if (id < p[3] && d.generic) return false;
        capacity += d.generic;
        if (d.name != cursor || cursor >= length) return false;
        const char *name = reinterpret_cast<const char *>(p + cursor);
        size_t bytes = size_t(length - cursor) * sizeof(U);
        auto end = static_cast<const char *>(memchr(name, 0, bytes < 1024 ? bytes : 1024));
        if (!end || end == name) return false;
        cursor += (end - name) / sizeof(U) + 1;
        if (d.argc > 3 || d.generic > 1 ||
            d.locals <= d.argc || d.locals > MaxLocals || !d.blocks || d.blocks > d.count ||
            d.count > MaxOps || d.types != cursor || d.starts != cursor + d.locals ||
            d.instructions != d.starts + d.blocks) return false;
        cursor = d.instructions + 15 * d.count;
        if (cursor > length || p[d.starts]) return false;
        for (U i = 0; i < d.locals; ++i) {
            U type = p[d.types + i];
            if (type > (d.generic ? Param : Bool) && !(id < p[3] && (type == Char || type == Byte)))
                return false;
        }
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
    return cursor == length && capacity <= MaxInstances;
}

// Each generic definition has at most two specializations (bool and u64).
struct Capacity {
    U instances = 0, ops = 0;
    void include(const U *words) {
        auto defs = reinterpret_cast<const Def *>(words + HeaderWords);
        U n = words[2];
        for (U i = 0; i < words[2]; ++i) {
            n += defs[i].generic;
            if (ops < defs[i].count) ops = defs[i].count;
        }
        if (instances < n) instances = n;
    }

    // 20 words/op plus prologue, one label, one call and two branch fixups/op.
    static constexpr U stride(U count) { return 16 + 27 * count; }
    size_t bytes(U jobs = 1) const { return size_t(jobs) * instances * stride(ops) * sizeof(U); }
};

inline bool read_request(std::vector<U> &words) {
    U header[HeaderWords];
    if (fread(header, sizeof(U), HeaderWords, stdin) != HeaderWords ||
        header[1] < HeaderWords || header[1] > MaxWords) return false;
    words.resize(header[1]);
    memcpy(words.data(), header, sizeof(header));
    size_t bytes = (words.size() - HeaderWords) * sizeof(U);
    return fread(words.data() + HeaderWords, 1, bytes, stdin) == bytes &&
           fgetc(stdin) == EOF && !ferror(stdin) && valid(words.data(), words.size());
}
