#pragma once
#include "lower.cuh"
#include <cstddef>
namespace front {
// AArch64 leaf and direct calls. Registers w0/w1 hold operands, SP indexes
// private four-byte MIR places. The prologue reserves one aligned page.
struct Code {
    Job &j;
    Reply *out;
    U pos, base, rel = 0;
    DEVICE void put(U word) {
        if (out)
            out->elf.text[base + pos] = word;
        ++pos;
    }
    DEVICE void literal(U reg, U v) {
        put(0x52800000 | ((v & 65535) << 5) | reg);
        if (v >> 16)
            put(0x72a00000 | ((v >> 16) << 5) | reg);
    }
    DEVICE void load(U reg, U slot) { put(0xb94003e0 | (slot << 10) | reg); }
    DEVICE void store(U slot) { put(0xb90003e0 | (slot << 10)); }
    DEVICE void jump(U target) { put(0x14000000 | (((out ? j.pc[target] : 0) - pos) & 0x03ffffff)); }
    DEVICE void run() {
        put(0xa9bf7bfd); // stp x29,x30,[sp,#-16]!
        put(0xd14007ff); // sub sp,sp,#4096
        store(0);
        jump(j.entry[0]);
        for (U i = 0; i < j.nir; ++i) {
            j.pc[i] = pos;
            Inst x = j.ir[i];
            switch (x.op) {
            case ConstantValue:
                literal(0, x.a);
                break;
            case Parameter:
                load(0, 0);
                break;
            case CopyValue:
                load(0, x.a);
                break;
            case Add:
            case Sub:
            case Mul:
                load(0, x.a);
                load(1, x.b);
                put(x.op == Add ? 0x0b010000 : x.op == Sub ? 0x4b010000 : 0x1b017c00);
                break;
            case Eq:
            case Ne:
            case Lt:
            case Le:
            case Gt:
            case Ge: {
                load(0, x.a);
                load(1, x.b);
                put(0x6b01001f);
                U inv = x.op == Eq   ? 1
                        : x.op == Ne ? 0
                        : x.op == Lt ? 2
                        : x.op == Le ? 8
                        : x.op == Gt ? 9
                                     : 3;
                put(0x1a9f07e0 | (inv << 12));
                break;
            }
            case Narrow:
                load(0, x.a);
                put(0x53001c00);
                break;
            case Invert:
                load(0, x.a);
                put(0x52000000);
                break;
            case External: {
                load(0, x.a);
                if (out) {
                    Wide *entry = out->elf.relocations[rel + x.b];
                    entry[0] = 4 * (base + pos);
                    entry[1] = (Wide(out->symbols + x.target) << 32) | 283;
                }
                put(0x94000000);
                break;
            }
            case Dispatch: {
                if (x.a)
                    load(0, x.a);
                U dest = out ? out->summary[x.target].word : 0;
                put(0x94000000 | ((dest - base - pos) & 0x03ffffff));
                break;
            }
            case IfZero:
                load(0, x.a);
                put(0x35000040);
                jump(x.target);
                jump(x.next);
                continue;
            case IfEqual:
                load(0, x.a);
                literal(1, x.b);
                put(0x6b01001f);
                put(0x54000041);
                jump(x.target);
                jump(x.next);
                continue;
            case Jump:
                jump(x.target);
                continue;
            case Return:
                load(0, x.a);
                put(0x914007ff);
                put(0xa8c17bfd);
                put(0xd65f03c0);
                continue;
            }
            store(x.dst);
            jump(x.next);
        }
        j.words = pos;
    }
};
DEVICE void section(Wide *p, U name, U type, U flags, U offset, U size, U link, U info, U align, U entsize) {
    p[0] = name | (Wide(type) << 32);
    p[1] = flags;
    p[3] = offset;
    p[4] = size;
    p[5] = link | (Wide(info) << 32);
    p[6] = align;
    p[7] = entsize;
}
#ifdef WARP_DEPENDENCIES
#include "../lexer-warp-dependencies/dependencies.cuh"
#endif
DEVICE void layout(const Arena &a, Workspace &w, Reply &r) {
#ifdef __CUDACC__
    U lane = threadIdx.x, i = lane + 1;
    if (!lane) {
        r.inventory.error = a.out.error;
        r.inventory.tokens = a.out.tokens;
        r.inventory.bodies = a.out.bodies;
    }
    r.inventory.body[i] = a.out.body[i];
    if (a.out.error != ~Wide(0))
        return;
    static_assert(MaxBodies == Tile);
    bool live = i <= a.out.bodies;
    auto &j = w.jobs[i];
    U error = live ? j.reason : 0;
#ifdef WARP_DEPENDENCIES
    error = propagate(a, w, lane, live, error);
#else
    __shared__ U reasons[MaxBodies + 1];
    reasons[i] = error;
    __syncthreads();
    for (U round = 0; round < a.out.bodies; ++round) {
        bool failed = false;
        if (live && !error) {
            for (U k = 0; k < j.nir; ++k)
                if (j.ir[k].op == Dispatch && reasons[j.ir[k].target]) {
                    failed = true;
                    break;
                }
        }
        if (!__syncthreads_or(failed))
            break;
        if (failed) {
            reasons[i] = error = Dependency;
            j.at = a.out.body[i].symbol_at;
        }
        __syncthreads();
    }
#endif
    bool ok = live && !error;
    int nodeCount = live ? int(j.t.count) : 0, nir = ok ? int(j.nir) : 0, words = ok ? int(j.words) : 0;
    auto totals = prefix({nodeCount, nir});
    __syncthreads();
    auto code = prefix({words, int(ok)});
    __syncthreads();
    auto refs = prefix({ok ? int(j.imports) : 0, 0});
    if (live) {
        r.summary[i] = {j.t.root,
                        U(nodeCount),
                        error,
                        j.at,
                        j.sig.input,
                        j.sig.result,
                        U(totals.count - nodeCount),
                        U(totals.level - nir),
                        U(nir),
                        U(code.count - words),
                        U(words),
                        ok ? U(code.level) : 0u};
        r.imports[i] = refs.count;
    }
    __syncthreads();
    if (lane != Tile - 1)
        return;
    r.nodes = totals.count;
    r.nir = totals.level;
    r.words = code.count;
    r.symbols = code.level;
#else
    r.inventory = a.out;
    if (a.out.error != ~Wide(0))
        return;
    // Do not publish a caller if its callee failed, even transitively.
    for (U round = 0; round < a.out.bodies; ++round) {
        bool changed = false;
        for (U i = 1; i <= a.out.bodies; ++i) {
            auto &j = w.jobs[i];
            if (j.reason)
                continue;
            for (U k = 0; k < j.nir; ++k)
                if (j.ir[k].op == Dispatch && w.jobs[j.ir[k].target].reason) {
                    j.reason = Dependency;
                    j.at = a.out.body[i].symbol_at;
                    changed = true;
                    break;
                }
        }
        if (!changed)
            break;
    }
    for (U i = 1; i <= a.out.bodies; ++i) {
        auto &j = w.jobs[i];
        auto &row = r.summary[i];
        row = {j.t.root,
               j.t.count,
               j.reason,
               j.at,
               j.sig.input,
               j.sig.result,
               r.nodes,
               r.nir,
               j.reason ? 0 : j.nir,
               r.words,
               j.reason ? 0 : j.words,
               j.reason ? 0 : ++r.symbols};
        r.imports[i] = r.imports[i - 1] + (j.reason ? 0 : j.imports);
        r.nodes += row.count;
        r.nir += row.nir;
        r.words += row.words;
    }
#endif
    if (r.nodes > Nodes || r.nir > Instructions || r.words > Text) {
        r.error = Capacity;
        return;
    }
    if (!r.symbols)
        return;
    auto &e = r.elf;
    auto *h = e.header;
    h[0] = 0x00010102464c457full;
    h[2] = 0x100b70001ull;
    h[5] = 64;
    h[6] = Wide(64) << 32;
    h[7] = (Wide(1) << 48) | (Wide(6) << 32) | (Wide(64) << 16);
    const char *names = "\0.shstrtab\0.strtab\0.symtab\0.text\0.rela.text";
    for (U i = 0; i < 44; ++i)
        e.names[i] = names[i];
    U rel = r.imports[a.out.bodies], count = r.symbols + 1;
    if (rel) {
        for (U k = 0; k < 2; ++k) {
            const char *name = k ? "front_xid_continue" : "front_xid_start";
            U at = 48 * count;
            for (U i = 0; name[i]; ++i)
                e.names[at + i] = name[i];
            e.symbols[count++] = {at, 0x12u, 0, 0};
        }
    }
    section(e.sections[1], 1, 3, 0, offsetof(Elf, names), 44, 0, 0, 1, 0);
    section(e.sections[2], 11, 3, 0, offsetof(Elf, names), 48 * count, 0, 0, 1, 0);
    section(e.sections[3], 19, 2, 0, offsetof(Elf, symbols), 24 * count, 2, 1, 8, 24);
    section(e.sections[4], 27, 1, 6, offsetof(Elf, text), 4 * r.words, 0, 0, 4, 0);
    section(e.sections[5], 33, 4, 0, offsetof(Elf, relocations), 24 * rel, 3, 4, 8, 24);
    r.bytes = offsetof(Elf, text) + 4 * r.words;
}
template <class Backend = Code> DEVICE void publish(Resolve q, Workspace &w, Reply &r, U b, U lane, U stride) {
    if (r.error || q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    auto &j = w.jobs[b];
    auto &row = r.summary[b];
    for (U i = lane + 1; i <= row.count; i += stride) {
        auto x = j.t.nodes[i];
        auto f = j.facts[i];
        r.expressions[row.first + i - 1] = {
            x.op,          q.at(x.first), q.at(x.last) + q.a.tokens[x.last].len,
            q.at(x.token), x.child,       x.next,
            f.type,        f.value,       f.def};
    }
    if (row.reason)
        return;
    for (U i = lane; i < j.nir; i += stride)
        r.ir[row.offset + i] = j.ir[i];
    if (lane)
        return;
    U name = row.symbol * 48;
    auto s = r.elf.names + name;
    const char *prefix = "raw_";
    for (U i = 0; i < 4; ++i)
        s[i] = prefix[i];
    for (U i = 0; i < 3; ++i)
        s[4 + i] = '0' + (b / (i == 0 ? 100 : i == 1 ? 10 : 1)) % 10;
    r.elf.symbols[row.symbol] = {name, (4u << 16) | 0x12u, 4 * row.word, 4 * row.words};
    Backend{j, &r, 0, row.word, r.imports[b - 1]}.run();
}
} // namespace front
