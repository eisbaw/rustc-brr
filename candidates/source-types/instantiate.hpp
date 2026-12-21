#pragma once
#include "catalog.hpp"
#include "../whole-source/parse.hpp"

namespace types {
// Source functions keep an open type slot until an actual argument binds
// it. Every argument and the result are checked with that same substitution.
__device__ U apply(U t, Key key) { return t == Param ? key.subst : t; }

struct Body : Parser {
    const Program &p;
    const Key key;
    Edges &edges;
    U inferred[Nodes + 1]{};

    __device__ U variant(const Adt &a) {
        U key = name();
        for (U j = 0; j < a.count; ++j)
            if (same(key, a.variants[j].name)) return j;
        fail_at(Unknown);
        return 0;
    }
    __device__ U adt(U key) {
        for (U j = 0; j < p.ntypes; ++j)
            if (same(key, p.types[j].name)) return j;
        return No;
    }
    __device__ void arguments(Context &c) {
        expect('(');
        if (eat(')')) return fail_at(Mismatch);
        c.step = Args;
        push(Operand);
    }
    __device__ void primary(Context &c) {
        if (!ident()) return Parser::primary(c);
        U at = name();
        c.step = Infix;
        U id = lookup(at);
        if (id != No) {
            c.lhs = node(Read, at, id);
            return;
        }
        Cursor token{text, tokens, at, end};
        if (token.is("matches") && eat('!')) {
            expect('(');
            id = lookup(name());
            expect(',');
            U j = adt(name());
            if (id >= f.argc || j == No || f.args[id] != AdtBase + j) return fail_at(Mismatch);
            expect(PathSep);
            auto &a = p.types[j];
            auto &v = a.variants[variant(a)];
            if (v.field) return fail_at(Unsupported);
            expect(')');
            c.lhs = node(IsVariant, at, node(Read, at, id), v.tag);
            return;
        }
        U j = adt(at);
        if (j != No) {
            const Adt &a = p.types[j];
            c.op = Construct;
            c.x = AdtBase + j;
            if (a.count) {
                expect(PathSep);
                auto &v = a.variants[variant(a)];
                c.z = v.tag;
                if (!v.field) {
                    c.lhs = node(Construct, at, c.x, 0, 0, c.z);
                    return;
                }
            }
        } else {
            c.op = Invoke;
            U closure = p.defs[key.def].closure;
            c.x = No;
            if (closure != No && same(p.defs[closure].name, at)) c.x = closure;
            else for (U i = 0; i < p.ndefs; ++i)
                if (p.defs[i].parent == No && same(at, p.defs[i].name)) c.x = i;
            if (c.x == No) return fail_at(Unknown);
        }
        arguments(c);
    }
    __device__ void call(Context &c) {
        if (c.op == Construct) {
            bool enumeration = p.types[c.x - AdtBase].count;
            if (c.y != (enumeration ? 1u : 2u)) return fail_at(Mismatch);
            c.lhs = node(Construct, c.start, c.x, enumeration ? 0 : c.args[0],
                         c.args[!enumeration], c.z);
            return;
        }
        auto &d = p.defs[c.x];
        if (d.parent != No) {
            if (c.y != 1) return fail_at(Mismatch);
            for (U j = 1; j < d.argc; ++j)
                c.args[j] = node(Read, c.start, d.captures[j - 1]);
        } else if (c.y != d.argc) return fail_at(Mismatch);
        Parser::call(c);
    }
    __device__ bool postfix(Context &c) {
        if (!eat('.')) return false;
        U at = pos;
        if (!eat(Number) || tokens[at].len != 1 || text[at] > '1') fail_at(Syntax);
        else c.lhs = node(Project, at, c.lhs, text[at] - '0');
        return true;
    }
    __device__ U infer(Node &n, U index) {
        U x = inferred[n.a <= Nodes ? n.a : 0];
        switch (n.kind) {
        case Read: return n.a < f.argc ? f.args[n.a] : 0;
        case Literal: return n.a;
        case Sequence: return n.a ? 0 : inferred[n.b];
        case IsVariant: return Bool;
        case If: return x == Bool && inferred[n.b] == inferred[n.c] ? inferred[n.b] : 0;
        case Binary: {
            U t = inferred[n.b];
            if (inferred[n.c] != t || !integer(t)) return 0;
            return n.a < 7 ? t : U(Bool);
        }
        case Construct: {
            auto &a = p.types[n.a - AdtBase];
            if (a.count) {
                for (U j = 0; j < a.count; ++j) {
                    auto &v = a.variants[j];
                    if (v.tag == n.d && v.field == inferred[n.c]) return n.a;
                }
                return 0;
            }
            return a.fields[0] == inferred[n.b] && a.fields[1] == inferred[n.c] ? n.a : 0;
        }
        case Project: {
            if (x < AdtBase || x == Param) return 0;
            const auto &a = p.types[x - AdtBase];
            if (a.count) return 0;
            n.c = n.b ? second_offset(a.layout) : 0;
            n.b = a.fields[n.b];
            return n.b;
        }
        case Invoke: {
            auto &d = p.defs[n.a];
            Key callee{n.a, Infer};
            for (U j = 0; j < d.argc; ++j) {
                U t = inferred[n.arg(j)];
                if (d.args[j] == Param && !callee.subst) {
                    if (t >= AdtBase && t != Param && p.types[t - AdtBase].count) return 0;
                    callee.subst = t;
                }
                if (t != apply(d.args[j], callee)) return 0;
            }
            if ((d.param != No && !callee.subst) || edges.count == Calls) return 0;
            edges.data[edges.count++] = {index, callee};
            return apply(d.result, callee);
        }
        default: return 0;
        }
    }
    // Bits 0..2 are uses, bits 3..5 are moves. Only enums are non-Copy.
    // Discriminant inspection uses a place without consuming it. Alternative
    // arms may each move it, while operands execute from left to right.
    __device__ void ownership() {
        unsigned char effect[Nodes + 1]{};
        for (U i = 1; i <= f.count; ++i) {
            auto &n = nodes[i - 1];
            U e = 0;
            auto append = [&](U next) {
                if ((e >> 3) & next) {
                    pos = n.span;
                    fail_at(Moved);
                }
                e |= next;
            };
            switch (n.kind) {
            case Read: {
                U t = inferred[i];
                if (t >= AdtBase && t != Param && p.types[t - AdtBase].count)
                    e = 9u << n.a;
                break;
            }
            case IsVariant: e = effect[n.a] & 7; break;
            case Project: e = effect[n.a]; break;
            case Sequence: e = effect[n.b]; break;
            case Invoke:
                for (U j = 0; j < p.defs[n.a].argc; ++j) append(effect[n.arg(j)]);
                break;
            case If:
                e = effect[n.a];
                append(effect[n.b] | effect[n.c]);
                break;
            case Binary: case Construct:
                e = effect[n.b];
                append(effect[n.c]);
                break;
            }
            if (err) return;
            effect[i] = e;
        }
    }
    __device__ void run(bool validate = false) {
        auto &d = p.defs[key.def];
        f.argc = d.argc;
        for (U j = 0; j < d.argc; ++j) {
            f.args[j] = apply(d.args[j], key);
            bind(d.vars[j]);
        }
        f.result = apply(d.result, key);
        push(Next);
        stack[0].x = visible;
        expressions(*this);
        if (pos != end) fail_at();
        if (err) return;
        for (U i = 1; i <= f.count; ++i) {
            auto &n = nodes[i - 1];
            if (!(inferred[i] = infer(n, i - 1))) {
                pos = n.span;
                return fail_at(Mismatch);
            }
        }
        if (f.result != inferred[f.count]) fail_at(Mismatch);
        else if (validate) ownership();
    }
};

// Additional rows in the ELF string table. The first symbol carries the
// complete nominal layout table, including private aggregate specializations.
constexpr U MetaWords = 1 + MaxTypes * (7 + Variants * 3);
__device__ void symbol(Function &f, U *tree, const char *scope, const Token *tok,
                       const Program &p, U id) {
    auto key = p.keys[id];
    auto &d = p.defs[key.def];
    char *s = (char *)(tree + f.name);
    s[f.length++] = 'g';
    s[f.length++] = '3';
    s[f.length++] = '2';
    for (U j = 0; j < 32; ++j) s[f.length++] = scope[j];
    s[f.length++] = '_';
    for (U j = 0; j < tok[d.name].len; ++j) s[f.length++] = scope[32 + d.name + j];
    if (!d.visible) {
        s[f.length++] = '$';
        s[f.length++] = "0123456789abcdef"[id >> 4];
        s[f.length++] = "0123456789abcdef"[id & 15];
    }
    s[f.length++] = 0;
    source::library_symbol(s, f, d.name);
    auto word = [&](U v) {
        for (U j = 0; j < 4; ++j) s[f.length++] = v >> (j * 8);
    };
    static_assert(36 + 6 + 63 + 3 + 1 + 15 + 4 * 4 <= NameWords * 4);
    word(key.def);
    word(key.subst);
    word(d.parent);
    word(d.argc);
    if (!id) {
        word(p.ntypes);
        for (U j = 0; j < p.ntypes; ++j) {
            auto &a = p.types[j];
            word(a.name);
            word(a.visible);
            word(a.sign);
            word(a.layout);
            word(a.count);
            word(a.fields[0]);
            word(a.fields[1]);
            for (U k = 0; k < a.count; ++k) {
                word(a.variants[k].name);
                word(a.variants[k].tag);
                word(a.variants[k].field);
            }
        }
    }
}

// One CTA walks successive reachable frontiers. Lanes type and lower
// independent specialized bodies. A single ordered merge interns the next
// frontier in source caller / postorder edge order for deterministic ELF.
__global__ void instantiate_source(const U *request, const Token *tok, Program *p,
                                  U *tree, Context *stack, Limits cap, Status *status) {
    U lane = threadIdx.x;
    const char *scope = (const char *)(request + 6);
    auto *funcs = reinterpret_cast<Function *>(tree + 6);
    // Check *all* declarations with a symbolic Copy parameter. A concrete
    // integer substitution must not give an unconstrained T arithmetic.
    // Reuse temporary body storage, without interning validation-only keys.
    if (*status != ~0ull) return;
    __syncthreads();
    for (U id = lane; id < p->ndefs; id += blockDim.x) {
        const Def &d = p->defs[id];
        Function f{};
        U offset = prefix(cap.items) + id * FunctionWords + NameWords + MetaWords;
        Cursor cursor{scope + 32, tok, d.body, d.end};
        Edges edges{};
        Body b{{cursor, 0, nullptr, f, (Node *)(tree + offset), stack + id * Depth},
               *p, {id, d.param == No ? U(Infer) : Param}, edges};
        b.run(true);
        if (b.err) reject(status, id, b.pos, b.err);
    }
    __syncthreads();
    U begin = 0;
    while (true) {
        U stop = p->nkeys;
        if (*status != ~0ull || begin == stop) break;
        __syncthreads();
        for (U id = lane; id < stop; id += blockDim.x) {
            if (id < begin) continue;
            Key key = p->keys[id];
            const Def &d = p->defs[key.def];
            Function f{};
            f.name = prefix(cap.items) + id * FunctionWords + (id ? MetaWords : 0);
            f.nodes = prefix(cap.items) + id * FunctionWords + NameWords + MetaWords;
            f.mutable_args = d.visible ? 0 : (2u << 16);
            Cursor cursor{scope + 32, tok, d.body, d.end};
            Body b{{cursor, 0, nullptr, f, (Node *)(tree + f.nodes), stack + id * Depth},
                   *p, key, p->edges[id]};
            b.run();
            if (b.err) reject(status, id, b.pos, b.err);
            else {
                symbol(f, tree, scope, tok, *p, id);
                funcs[id] = f;
            }
        }
        __syncthreads();
        if (!lane && *status == ~0ull) {
            for (U i = begin; i < stop; ++i) {
                auto &out = p->edges[i];
                auto *nodes = (Node *)(tree + funcs[i].nodes);
                for (U j = 0; j < out.count; ++j) {
                    auto &e = out.data[j];
                    U dest = 0;
                    while (dest < p->nkeys && (p->keys[dest].def != e.key.def ||
                           p->keys[dest].subst != e.key.subst)) ++dest;
                    if (dest == p->nkeys) {
                        if (dest >= min(cap.items, Max)) {
                            reject(status, i, nodes[e.node].span, Limit);
                            break;
                        }
                        p->keys[p->nkeys++] = e.key;
                    }
                    nodes[e.node].a = dest;
                }
            }
        }
        begin = stop;
        __syncthreads();
    }
    if (!lane) *reinterpret_cast<Header *>(tree) = {hir::Magic, cap.tree_words, p->nkeys, 0, 0, 0};
}
} // namespace types
