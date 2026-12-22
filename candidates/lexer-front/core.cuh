#pragma once
#include "emit.cuh"
#include "closure.cuh"
namespace front {
DEVICE void buildTree(Resolve q, Workspace &w, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    auto &j = w.jobs[b];
    j.sig = {};
    j.reason = j.at = j.nir = j.words = j.imports = 0;
    parse(q, b, j.t);
    j.t.nodes[0] = {};
    for (U i = 0; i <= j.t.count; ++i)
        j.facts[i] = {};
    if (j.t.error || !j.t.root) {
        j.reason = Syntax;
        j.at = q.at(j.t.error);
        j.t.count = j.t.root = 0;
        return;
    }
    signature(q, w.scope, b, j);
}
DEVICE void compile(Resolve q, Workspace &w, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    auto &j = w.jobs[b];
    if (j.reason)
        return;
    closure(q, b, w);
    if (j.t.count >= Limit) {
        j.reason = Capacity;
        j.at = q.a.out.body[b].symbol_at;
        return;
    }
    Checker{q, w, j, j.t}.check();
    if (!j.reason)
        Lower{j, q}.run();
    if (!j.reason)
        Code{j, nullptr, 0, 0}.run();
}
} // namespace front
