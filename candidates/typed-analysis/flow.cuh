#pragma once

// Continuation graph over dense HIR IDs. Each expression has one evaluation
// point reached after its operands. Branch nodes dispatch on a computed
// condition. Arm tests remain symbolic and locals are tracked as whole places.
using Bits = unsigned long long;
struct Point {
    U body, next, other, ty, method, args;
    Bits gen, kill, live, temp, binding;
};

struct Graph {
    Image q;
    Point *points;
    U body, start, end;

    HD U visit(U i, U next, U depth) {
        if (!i || depth > 80 || i < start || i >= end)
            return 0;
        auto n = q.node(i);
        auto s = q.syntax(i);
        auto e = q.edges(i);
        auto t = q.typed()[i];
        auto &p = points[i];
        p.body = body;
        p.next = next;
        p.ty = t.after;
        p.method = t.method;
        p.args = t.args;
        ++depth;
        if (q.op(i, "Closure"))
            return i; // independent body
        if (q.op(i, "Path") && n.target == 2) {
            p.gen = points[n.index].binding;
            return i;
        }
        if (q.op(i, "If") && s.count >= 2) {
            p.next = visit(e[1], next, depth);
            p.other = s.count == 3 ? visit(e[2], next, depth) : next;
            return visit(e[0], i, depth);
        }
        if (q.op(i, "Binary") && s.count == 2 && (q.eq(n.name, "And") || q.eq(n.name, "Or"))) {
            p.other = visit(e[1], next, depth);
            return visit(e[0], i, depth);
        }
        if (q.op(i, "Loop") && s.count == 1) {
            // Reserve the fallthrough destination while building loop edges.
            p.next = visit(e[0], i, depth);
            return i;
        }
        if (q.op(i, "Continue") || q.op(i, "Break")) {
            if (s.tag < start || s.tag >= end)
                return 0;
            p.next = q.op(i, "Break") ? points[s.tag].next : s.tag;
        }
        if (q.op(i, "Ret"))
            p.next = 0;
        if (q.op(i, "Match") && s.count) {
            U fail = 0;
            for (U j = s.count; j > 1; --j) {
                U arm = e[j - 1];
                auto a = q.edges(arm);
                U size = q.syntax(arm).count;
                if (size != 2 && size != 3)
                    return 0;
                U success = visit(a[size - 1], next, depth);
                if (size == 3) {
                    // The pattern node dispatches on the evaluated guard.
                    auto &test = points[a[0]];
                    test.body = body;
                    test.next = success;
                    test.other = fail;
                    success = visit(a[1], a[0], depth);
                }
                points[arm].body = body;
                points[arm].next = success;
                points[arm].other = fail;
                fail = arm;
            }
            p.next = fail;
            return visit(e[0], i, depth);
        }
        if (q.op(i, "Let") && s.count >= 2) {
            if (q.op(e[0], "Binding"))
                p.kill = points[e[0]].binding;
            return visit(e[1], i, depth);
        }
        if (q.op(i, "Assign") && s.count == 2) {
            U lhs = visit(e[0], i, depth);
            if (lhs && q.node(e[0]).target == 2) {
                p.kill = points[lhs].gen;
                points[lhs].gen = 0;
            }
            return visit(e[1], lhs, depth);
        }
        U at = i;
        for (U j = s.count; j > U(q.op(i, "MethodCall")); --j)
            at = visit(e[j - 1], at, depth);
        return at;
    }
};

// One block per HIR owner. Nested closure bodies use disjoint nodes and
// separate exits. Only the normal CFG is modeled, with no unwind edges.
HD void flow(Image q, Point *points, U *types, U owner, U lane, U stride) {
    auto range = q.p + 11 + 5 * q.p[1] + 5 * owner;
    U base = range[2], end = base + range[3];
    for (U i = base + lane; i < end; i += stride) {
        points[i] = {};
        types[i] = q.typed()[i].scalar;
    }
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    if (!lane) {
        U index = 0;
        for (U i = base; i < end; ++i)
            if (q.op(i, "Binding"))
                points[i].binding = 1ull << index++;
        for (U j = 0; j < q.count(); ++j) {
            auto b = q.body(j);
            if (q.node(b.value).owner == range[0])
                Graph{q, points, b.def, base, end}.visit(b.value, 0, 0);
        }
    }
#ifdef __CUDA_ARCH__
    __syncthreads();
#endif
    for (;;) {
        bool changed = false;
        for (U i = base + lane; i < end; i += stride) {
            auto &p = points[i];
            Bits out = (p.next ? points[p.next].live : 0) | (p.other ? points[p.other].live : 0);
            p.temp = p.gen | (out & ~p.kill);
            changed |= p.live != p.temp;
        }
#ifdef __CUDA_ARCH__
        changed = __syncthreads_or(changed);
#endif
        if (!changed)
            return;
        for (U i = base + lane; i < end; i += stride)
            points[i].live = points[i].temp;
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
    }
}
