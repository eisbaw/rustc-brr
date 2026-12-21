#pragma once
#include "../whole-source/parse.hpp"

namespace source {
// Parse unsigned expressions into the same postorder nodes as body HIR.
// A Read here refers to a crate constant, never a local variable.
struct ConstParser : Parser {
    bool terminated = false;
    __device__ void primary(Context &c) {
        if (peek() == Number || peek() == '(') return Parser::primary(c);
        U at = name();
        if (err) return;
        U ref = symbols->lookup(*this, at);
        if (ref == Missing || ref < ConstBase) return fail_at(Unknown);
        if (symbols->entries[ref].type != f.result) return fail_at(Mismatch);
        c.lhs = node(Read, at, ref - ConstBase);
        c.step = Infix;
    }
    __device__ bool postfix(Context &) {
        if (depth == 1 && eat(';')) {
            terminated = true;
            if (peek() != End) fail_at();
        }
        return false;
    }
};

__device__ inline Node *scratch_nodes(U *tree, Limits cap, U i) {
    return reinterpret_cast<Node *>(tree + prefix(cap.items) + i * FunctionWords);
}

// The parser stack and HIR storage are reclaimed by parse_bodies after the
// evaluation barrier. No host-visible tables or per-query kernel launches.
__global__ void evaluate_constants(const U *request, const Token *tok, Symbols *symbols, U *tree,
                                   Context *stack, Limits cap, Status *status) {
    if (!tree[2]) return;
    U n = symbols->nconst;
    if (!n) return;
    const char *text = reinterpret_cast<const char *>(request + 6) + request[3];
    bool bad = false;
    for (U i = threadIdx.x; i < n; i += blockDim.x) {
        const Entry &e = symbols->entries[ConstBase + i];
        Function f{};
        f.result = e.type;
        Cursor c{text, tok, e.begin, e.end};
        ConstParser p{{c, 0, symbols, f, scratch_nodes(tree, cap, i), stack + i * Depth}};
        p.push(Operand);
        p.expressions(p);
        if (!p.terminated) p.fail_at();
        if (p.err) {
            reject(status, ConstBase + i, p.pos, p.err);
            bad = true;
        }
        symbols->values[i] = {f.count, 0, 0, {}};
    }
    if (__syncthreads_or(bad)) {
        if (!threadIdx.x) tree[2] = 0;
        return;
    }
    // Read only previously published answers. A blocked query resumes at
    // its first unresolved dependency. Each round publishes at least one
    // answer or reports a cycle. Every intermediate result checks overflow.
    while (true) {
        bool progress = false, pending = false;
        U blocked = Missing;
        for (U i = threadIdx.x; i < n; i += blockDim.x) {
            Constant &q = symbols->values[i];
            if (q.ready) continue;
            const Entry &e = symbols->entries[ConstBase + i];
            Node *nodes = scratch_nodes(tree, cap, i);
            U error = 0;
            for (; q.cursor < q.nodes; ++q.cursor) {
                Node &op = nodes[q.cursor];
                Arg v{};
                if (op.kind == Literal) {
                    if (op.a && op.a != e.type) error = Mismatch;
                    if (e.type == U32 && op.c) error = Overflow;
                    v = {1, op.b, op.c, 0, size(e.type)};
                } else if (op.kind == Read) {
                    const Constant &dep = symbols->values[op.a];
                    if (!dep.ready) break;
                    v = dep.value;
                } else if (op.kind == Binary && op.a <= 6) {
                    auto value = [&](U id) {
                        Node &a = nodes[id-1];
                        return Arg{1, a.b, a.c, 0, size(e.type)};
                    };
                    if (!fold(op.a, e.type, value(op.b), value(op.c), v)) error = Overflow;
                } else error = Unsupported;
                if (error) {
                    reject(status, ConstBase + i, op.span, error);
                    bad = true;
                    break;
                }
                op.b = v.a;
                op.c = v.b;
                q.value = v;
            }
            if (q.cursor == q.nodes) progress = true;
            else {
                pending = true;
                blocked = min(blocked, i);
            }
        }
        if (__syncthreads_or(bad)) {
            if (!threadIdx.x) tree[2] = 0;
            return;
        }
        if (!__syncthreads_or(pending)) return;
        if (!__syncthreads_or(progress)) {
            if (blocked != Missing)
                reject(status, ConstBase + blocked, symbols->entries[ConstBase + blocked].name, Cycle);
            if (!threadIdx.x) tree[2] = 0;
            return;
        }
        for (U i = threadIdx.x; i < n; i += blockDim.x) {
            Constant &q = symbols->values[i];
            q.ready = q.cursor == q.nodes;
        }
        __syncthreads();
    }
}
} // namespace source
