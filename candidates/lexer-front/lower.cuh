#pragma once
#include "types.cuh"

namespace front {
// Each expression has a destination local and a normal successor. Symbolic
// entry labels let the parent wire lazy operands before lowering its children.
struct Lower {
    Job &j;
    Resolve q;
    DEVICE U emit(U op, U dst, U a, U b, U target, U next) {
        if (j.nir == MaxIR) {
            j.reason = Capacity;
            return 0;
        }
        U i = j.nir++;
        j.ir[i] = {op, dst, a, b, target, next};
        return i;
    }
    DEVICE U expr(U i, U dest, U next) {
        if (!i)
            return next;
        j.dest[i] = dest;
        j.cont[i] = next;
        return MaxIR + i;
    }
    DEVICE U label(U id) {
        U steps = 0;
        while (id >= MaxIR && id <= MaxIR + Limit && ++steps <= Limit)
            id = j.entry[id - MaxIR];
        if (id >= j.nir)
            j.reason = Incomplete;
        return id;
    }
    DEVICE U node(U i) {
        auto &t = j.t;
        auto x = t.nodes[i];
        U a = x.child, b = t.nodes[a].next, c = t.nodes[b].next;
        U dst = j.dest[i], next = j.cont[i];
        auto f = j.facts[i];
        switch (x.op) {
        case BlockExpr: {
            U last = next;
            for (U k = a; k; k = t.nodes[k].next) {
                U sibling = t.nodes[k].next;
                expr(k, sibling ? k : dst, sibling ? MaxIR + sibling : next);
            }
            return a ? MaxIR + a : last;
        }
        case Lit:
            return emit(ConstantValue, dst, f.value, 0, 0, next);
        case PathExpr:
            if (f.def == j.sig.param)
                return emit(Parameter, dst, 0, 0, 0, next);
            if (f.type >= EnumBase)
                return emit(ConstantValue, dst, f.value, 0, 0, next);
            return emit(CopyValue, dst, f.value, 0, 0, next);
        case ReturnExpr:
            return expr(a, a, emit(Return, 0, a, 0, 0, 0));
        case LetExpr:
            return expr(b, a, next);
        case IfExpr: {
            U yes = expr(b, dst, next), no = expr(c, dst, next);
            return expr(a, a, emit(IfZero, 0, a, 0, no, yes));
        }
        case Binary:
            if (!f.value) {
                U rhs = expr(b, dst, next), shortCircuit = emit(CopyValue, dst, a, 0, 0, next);
                bool both = q.kind(x.token) == Both;
                return expr(a, a,
                            emit(IfZero, 0, a, 0, both ? shortCircuit : rhs, both ? rhs : shortCircuit));
            }
            return expr(a, a, expr(b, b, emit(f.value, dst, a, b, 0, next)));
        case Unary:
            if (f.type >= EnumBase)
                return expr(a, dst, next);
            return expr(a, a, emit(Invert, dst, a, 0, 0, next));
        case Cast:
            if (f.type == U8)
                return expr(a, a, emit(Narrow, dst, a, 0, 0, next));
            return expr(a, dst, next);
        case MethodCall:
        case CallExpr: {
            U arg = x.op == MethodCall ? a : b;
            if (x.op == CallExpr && f.value) {
                U slot = j.imports++;
                return expr(arg, arg, emit(External, dst, arg, slot, f.value, next));
            }
            return expr(arg, arg, emit(Dispatch, dst, arg, 0, f.def, next));
        }
        case MatchExpr: {
            U first = j.nir, prev = ~0u;
            bool total = false;
            for (U arm = b; arm; arm = t.nodes[arm].next) {
                U v = j.tail[arm], hit = expr(v, dst, next);
                for (U k = t.nodes[arm].child; k != v; k = t.nodes[k].next) {
                    if (total)
                        continue;
                    total = t.nodes[k].op == Wildcard || (!t.nodes[arm].next && t.nodes[k].next == v);
                    U branch = emit(total ? Jump : IfEqual, 0, a, j.facts[k].value, hit, 0);
                    if (prev != ~0u)
                        j.ir[prev].next = branch;
                    prev = branch;
                }
            }
            if (!total)
                j.reason = Incomplete;
            return expr(a, a, first);
        }
        default:
            j.reason = Incomplete;
            return 0;
        }
    }
    DEVICE void run() {
        U root = j.t.root;
        for (U i = 0; i <= j.t.count; ++i)
            j.dest[i] = 0;
        expr(root, root, emit(Return, 0, root, 0, 0, 0));
        for (U k = 1; k <= j.t.count && !j.reason; ++k) {
            U i = j.order[k];
            if (j.dest[i])
                j.entry[i] = node(i);
        }
        if (j.reason)
            return;
        j.entry[0] = label(MaxIR + root);
        for (U k = 0; k < j.nir; ++k) {
            auto &ins = j.ir[k];
            if (ins.op == Jump || ins.op == IfZero || ins.op == IfEqual)
                ins.target = label(ins.target);
            if (ins.op != Return && ins.op != Jump)
                ins.next = label(ins.next);
        }
    }
};
} // namespace front
