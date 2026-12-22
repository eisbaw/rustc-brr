#pragma once
#include "../whole-source/lex.hpp"

namespace source {
// Dense function IDs are the MIR call targets. Constants occupy a disjoint
// range in the same value namespace and never acquire a linkage symbol.
constexpr U ConstBase = 2048, Buckets = 8192, Missing = ~0u;
struct Entry {
    U name, begin, end, hidden, next, type;
};
struct Constant {
    U nodes, cursor, ready;
    Arg value;
};
struct Symbols {
    U heads[Buckets];
    Entry entries[2 * ConstBase];
    U nconst;
    Constant values[ConstBase];

    __device__ static U bucket(const Cursor &c, U at) {
        U hash = 2166136261u;
        for (U i = 0; i < c.tokens[at].len; ++i)
            hash = (hash ^ U(c.text[at + i])) * 16777619u;
        return hash % Buckets;
    }
    __device__ U lookup(const Cursor &c, U at) const {
        for (U i = heads[bucket(c, at)]; i != Missing; i = entries[i].next)
            if (c.same(entries[i].name, at)) return i;
        return Missing;
    }
};

constexpr U MaxMarks = 4096;
__device__ inline bool declaration(const char *text, const Token *tokens, U i, U bytes) {
    U k = tokens[i].kind;
    return k == Public || k == Fn || (k == Name && Cursor{text, tokens, i, bytes}.is("const"));
}

// Both scans supply source-order marks to the same binder. Bucket insertion
// order is irrelevant since duplicate keys are rejected before publication.
__device__ inline void bind_declarations(const U *request, const Token *tokens, Symbols *symbols,
                                         U *tree, Limits cap, Status *status, const U *marks,
                                         U total) {
    __shared__ U starts[MaxMarks];
    const char *crate = (const char *)(request + 6);
    U len = request[3];
    const char *text = crate + len;
    for (U i = threadIdx.x; i < len; i += blockDim.x)
        if (!alpha(crate[i]) && !digit(crate[i]))
            reject(status, 0, 0, Syntax);
    for (U i = threadIdx.x; i < Buckets; i += blockDim.x)
        symbols->heads[i] = Missing;
    if (!total || total > MaxMarks) {
        if (!threadIdx.x)
            reject(status, 0, 0, total ? U(Limit) : U(Syntax));
        return;
    }
    U all = compact(total, starts, MaxMarks, [&](U i) { return tokens[marks[i]].kind != Public; });
    auto pub = [&](U j) { return j && tokens[marks[j-1]].kind == Public; };
    auto start = [&](U i) { U j = starts[i]; return marks[j - pub(j)]; };
    // Use the two ID ranges to stage stable positions, then fill entries.
    // The positions must survive until the next scan, so reuse the table's
    // value space only after the declarations have been bound.
    __shared__ U positions[ConstBase];
    U count = 0;
    for (U phase = 0; phase < 2; ++phase) {
        U n = compact(all, positions, cap.items, [&](U i) {
            return (tokens[marks[starts[i]]].kind != Fn) == bool(phase);
        });
        if ((!n && !phase) || n > cap.items) {
            if (!threadIdx.x) reject(status, 0, 0, n ? U(Limit) : U(Syntax));
            return;
        }
        if (!phase) count = n;
        else if (!threadIdx.x) symbols->nconst = n;
        bool bad = false;
        for (U j = threadIdx.x; j < n; j += blockDim.x) {
            U id = phase * ConstBase + j, i = positions[j];
            U begin = start(i), end = i + 1 < all ? start(i + 1) : cap.bytes;
            Cursor c{text, tokens, i ? begin : 0, end};
            c.skip();
            bool valid = c.pos == begin;
            bool visible = c.eat(Public);
            valid &= phase ? (!visible && c.take("const")) : c.eat(Fn);
            U name = c.pos;
            if (!valid || !c.ident()) {
                reject(status, id, name, Syntax);
                bad = true;
                continue;
            }
            c.advance();
            U type = Infer;
            if (phase) {
                valid = c.eat(':');
                type = c.take("u64") ? U64 : c.take("u32") ? U32 : c.take("usize") ? Usize : Infer;
                if (!valid || !type || !c.eat('=')) {
                    reject(status, id, c.pos, Syntax);
                    bad = true;
                    continue;
                }
            }
            U prev = atomicExch(symbols->heads + Symbols::bucket(c, name), id);
            symbols->entries[id] = {name, c.pos, end, visible ? 0u : 2u, prev, type};
        }
        if (__syncthreads_or(bad)) return;
    }
    Cursor c{text, tokens, 0, cap.bytes};
    bool duplicate = false;
    for (U i = threadIdx.x; i < all; i += blockDim.x) {
        U id = i < count ? i : ConstBase + i - count;
        U name = symbols->entries[id].name;
        for (U j = symbols->heads[Symbols::bucket(c, name)]; j != Missing; j = symbols->entries[j].next) {
            U other = symbols->entries[j].name;
            if (other < name && c.same(name, other)) {
                reject(status, id, name, Duplicate);
                duplicate = true;
                break;
            }
        }
    }
    if (!__syncthreads_or(duplicate) && !threadIdx.x)
        *reinterpret_cast<Header *>(tree) = {hir::Magic, cap.tree_words, count, 0, 0, 0};
}

__global__ void catalog(const U *request, const Token *tokens, Symbols *symbols, U *tree, Limits cap,
                        Status *status) {
    __shared__ U marks[MaxMarks];
    const char *text = reinterpret_cast<const char *>(request + 6) + request[3];
    U total = compact(cap.bytes, marks, MaxMarks, [&](U i) {
        return declaration(text, tokens, i, cap.bytes);
    });
    bind_declarations(request, tokens, symbols, tree, cap, status, marks, total);
}
} // namespace source
