#pragma once
#include "wire.hpp"

// Each key represents either a monomorphic definition or a concrete substitution
// for the single type parameter. Instance zero is the sole exported function.
struct Key { U def, type; };
struct Graph {
    U count;
    Key keys[MaxInstances];
    U target[MaxInstances][MaxOps];
};
struct Body {
    Ins ins[MaxOps];
    U types[MaxLocals], live[MaxOps], color[MaxLocals];
    U passes, colors, folded, eliminated;
};

DEVICE inline U subst(U t, Key key) { return t == Param ? key.type : t; }

DEVICE inline void specialize(Program p, Graph &g) {
    g.keys[0] = {p.words[3], Unit};
    g.count = 1;
    for (U id = 0; id < g.count; ++id) {
        Key key = g.keys[id];
        const Def &d = p.def(key.def);
        for (U pc = 0; pc < d.count; ++pc) {
            const auto &s = p.at(d, pc);
            if (s.op != Call) continue;
            Key next{s.other, subst(s.subst, key)};
            U j = 0;
            while (j < g.count && (g.keys[j].def != next.def || g.keys[j].type != next.type))
                ++j;
            // Each validated definition has either one or two possible instances.
            if (j == g.count) g.keys[g.count++] = next;
            g.target[id][pc] = j;
        }
    }
}

DEVICE inline Wide bits(Operand a) { return (Wide(a.high) << 32) | a.low; }

DEVICE inline bool simplify(Ins &s) {
    const Operand *args = s.src;
    if (s.op == Branch && args[0].literal) {
        s.op = Jump;
        if (bits(args[0])) s.next = s.other;
        return true;
    }
    if (s.op < Add || s.op > Gt || !args[0].literal || !args[1].literal) return false;
    Wide a = bits(args[0]), b = bits(args[1]);
    Wide v = s.op == Add ? a + b : s.op == Sub ? a - b : s.op == Lt ? a < b : a > b;
    s.op = Copy;
    s.src[0] = {1, U(v), U(v >> 32)};
    return true;
}

DEVICE inline U bit(U index) { return 1u << index; }

DEVICE inline U live_out(const Ins &s, U pc, const U *live) {
    if (s.op == Return) return 0;
    if (s.op == Branch) return live[s.next] | live[s.other];
    if (s.op == Jump || s.op == Call) return live[s.next];
    return live[pc + 1];
}

// Dead pure expressions contribute no uses. Calls are always sequenced.
DEVICE inline U transfer(const Ins &s, U out) {
    if (s.op == Return) return bit(0);
    if (s.op == Jump || (s.op <= Gt && !(out & bit(s.dst)))) return out;
    U in = s.op == Branch ? out : out & ~bit(s.dst);
    U n = s.op == Call ? s.argc : s.op == Copy || s.op == Branch ? 1 : 2;
    for (U a = 0; a < n; ++a)
        if (!s.src[a].literal) in |= bit(s.src[a].low);
    return in;
}

DEVICE inline void prepare(Program p, const Graph &g, U id, Body &b, U pc) {
    const Def &d = p.def(g.keys[id].def);
    Ins s = p.at(d, pc);
    if (s.op == Jump || s.op == Branch || s.op == Call) s.next = p.start(d, s.next);
    if (s.op == Branch) s.other = p.start(d, s.other);
    if (s.op == Call) s.other = g.target[id][pc];
    if (simplify(s)) s.subst = 1; // count folded expressions after the barrier
    b.ins[pc] = s;
}

DEVICE inline void allocate(const Def &d, Body &b) {
    U conflicts[MaxLocals] = {};
    for (U pc = 0; pc < d.count; ++pc) {
        auto &s = b.ins[pc];
        b.folded += (s.op == Copy || s.op == Jump) && s.subst;
        if (s.op <= Gt && !(live_out(s, pc, b.live) & bit(s.dst))) {
            s.op = Dead;
            ++b.eliminated;
        }
        // Every pair simultaneously live at a program point interferes.
        U mask = b.live[pc];
        for (U l = 0; l < d.locals; ++l)
            if (mask & bit(l)) conflicts[l] |= mask;
    }
    for (U l = 0; l < d.locals; ++l) {
        U used = 0;
        for (U j = 0; j < l; ++j)
            if (conflicts[l] & bit(j)) used |= bit(b.color[j]);
        U color = 0;
        while (used & bit(color)) ++color;
        b.color[l] = color;
        if (b.colors <= color) b.colors = color + 1;
    }
}
