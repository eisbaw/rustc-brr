// Collect a lexical candidate before any sibling has a type. Zero means
// no local, ~0 means the answer depends on the typed pattern. The PC table
// is unused until layout, after the entire body has been lowered.
static_assert(MaxIR > Limit);
DEVICE U lexicalSlot(Resolve q, const Job &j, U i) {
    auto nodes = j.t.nodes;
    U name = nodes[i].token;
    for (U k = i; k != j.t.root && j.parent[k]; k = j.parent[k]) {
        auto outer = nodes[j.parent[k]];
        if (outer.op != BlockExpr && outer.op != WhileExpr && outer.op != ArmExpr)
            continue;
        U best = 0;
        for (U h = outer.child; h && h != k; h = nodes[h].next) {
            if (outer.op == ArmExpr) {
                // Only inference can distinguish a binding from a variant,
                // guard or value. Leave shadowing to the typed lookup.
                for (U t = nodes[h].first; t <= nodes[h].last; ++t)
                    if (q.equal(t, name))
                        return ~0u;
                continue;
            }
            if (nodes[h].op != LetExpr || !nodes[h].child)
                continue;
            U pat = nodes[h].child, t = nodes[pat].first;
            if (q.kind(t) == '(') {
                for (U part = 0; part < 3; ++part)
                    if (q.equal(t + 1 + 2 * part, name))
                        best = 4 * pat + part + 1;
            } else {
                t += outer.op == WhileExpr ? 2 : U(q.word(t, "mut"));
                if (q.equal(t, name))
                    best = 4 * pat;
            }
        }
        if (best)
            return best;
    }
    return 0;
}

__global__ void bindingSlots(const Source *src, Arena *a, Module *g, Response *r) {
    Resolve q{{{*src, *a}}};
    U b = blockIdx.x + 1;
    if (!candidate(q, *g, *r, b))
        return;
    auto &j = g->jobs[b];
    for (U i = threadIdx.x + 1; i <= j.t.count; i += blockDim.x) {
        auto x = j.t.nodes[i];
        j.pc[i] = x.op == PathExpr && x.first == x.last ? lexicalSlot(q, j, i) : ~0u;
    }
}
