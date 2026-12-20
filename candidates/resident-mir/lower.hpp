#pragma once
#include "wire.hpp"

// Each key represents either a monomorphic definition or a concrete substitution
// for the single type parameter. Export indices equal their definition indices.
struct Key { U def, type; };
struct Graph {
    U count;
    Key keys[MaxInstances];
    U instance[MaxDefs][3];
    // Types reached by the fixed point, one bit per substitution.
    U reached[MaxDefs];
};
template<U N> struct BodyStorage {
    Ins ins[N];
    U types[MaxLocals], live[N], color[MaxLocals];
    U passes, colors, folded, eliminated;
};
using Body = BodyStorage<MaxOps>;

DEVICE inline U subst(U t, Key key) { return t == Param ? key.type : t; }


// All exports are roots. Propagate generic substitutions to a fixed point.
// A CUDA block shares this traversal; the CPU uses the same canonical ordering.
DEVICE inline void specialize(Program p, Graph &g) {
#ifdef __CUDA_ARCH__
    const U lane = threadIdx.x, width = blockDim.x;
#else
    const U lane = 0, width = 1;
#endif
    U roots = p.words[3], n = p.words[2];
    for (U i = lane; i < n; i += width) {
        g.reached[i] = i < roots;
        if (i < roots) {
            g.keys[i] = {i, Unit};
            g.instance[i][Unit] = i;
        }
    }
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    for (;;) {
        bool changed = false;
        for (U i = lane; i < n; i += width) {
#ifdef __CUDA_ARCH__
            U seen = atomicOr(g.reached + i, 0u);
#else
            U seen = g.reached[i];
#endif
            if (!seen) continue;
            const auto &d = p.def(i);
            for (U pc = 0; pc < d.count; ++pc) {
                const auto &s = p.at(d, pc);
                if (s.op != Call) continue;
                U bits = s.subst == Param ? seen : 1u << s.subst;
#ifdef __CUDA_ARCH__
                U old = atomicOr(g.reached + s.other, bits);
#else
                U old = g.reached[s.other];
                g.reached[s.other] |= bits;
#endif
                changed |= (bits & ~old) != 0;
            }
        }
#ifdef __CUDA_ARCH__
        if (!__syncthreads_or(changed)) break;
#else
        if (!changed) break;
#endif
    }
    if (!lane) {
        g.count = roots;
        for (U i = roots; i < n; ++i)
            for (U t = Unit; t <= Bool; ++t)
                if (g.reached[i] & (1u << t)) {
                    g.keys[g.count] = {i, t};
                    g.instance[i][t] = g.count++;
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
    if (s.op < Add || s.op > Ne || !args[0].literal || !args[1].literal) return false;
    Wide a = bits(args[0]), b = bits(args[1]);
    Wide v = s.op == Add ? a + b : s.op == Sub ? a - b : s.op == Lt ? a < b : s.op == Gt ? a > b :
             s.op == Le ? a <= b : s.op == Ge ? a >= b : s.op == Eq ? a == b : a != b;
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
    if (s.op == Jump || (s.op <= Ne && !(out & bit(s.dst)))) return out;
    U in = s.op == Branch ? out : out & ~bit(s.dst);
    U n = s.op == Call ? s.argc : s.op == Copy || s.op == Branch ? 1 : 2;
    for (U a = 0; a < n; ++a)
        if (!s.src[a].literal) in |= bit(s.src[a].low);
    return in;
}

template<U N>
DEVICE inline void prepare(Program p, const Graph &g, U id, BodyStorage<N> &b, U pc) {
    const Def &d = p.def(g.keys[id].def);
    Ins s = p.at(d, pc);
    if (s.op == Jump || s.op == Branch || s.op == Call) s.next = p.start(d, s.next);
    if (s.op == Branch) s.other = p.start(d, s.other);
    if (s.op == Call) s.other = g.instance[s.other][subst(s.subst, g.keys[id])];
    if (simplify(s)) s.subst = 1; // count folded expressions after the barrier
    b.ins[pc] = s;
}

template<U N>
DEVICE inline void serial_conflicts(const Def &d, BodyStorage<N> &b, U *conflicts) {
    for (U pc = 0; pc < d.count; ++pc) {
        auto &s = b.ins[pc];
        b.folded += (s.op == Copy || s.op == Jump) && s.subst;
        if (s.op <= Ne && !(live_out(s, pc, b.live) & bit(s.dst))) {
            s.op = Dead;
            ++b.eliminated;
        }
        // Every pair simultaneously live at a program point interferes.
        U mask = b.live[pc];
        for (U l = 0; l < d.locals; ++l)
            if (mask & bit(l)) conflicts[l] |= mask;
    }
}

template<U N>
DEVICE inline void color_locals(const Def &d, BodyStorage<N> &b, const U *conflicts) {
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
