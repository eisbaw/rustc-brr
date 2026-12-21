#pragma once

// Seed concrete type variables for every owner, including closures whose
// enclosing queries later fail. Never assume a particular overloaded
// arithmetic result when either operand remains unconstrained. Each sweep
// reads a frozen previous row so adjacent lanes can process parent and child.
constexpr U Sweeps = 12;
HD U infer_node(Image q, U i, const U *prev) {
    if (prev[i])
        return prev[i];
    auto &n = q.node(i);
    auto s = q.syntax(i);
    auto edges = q.edges(i);
    auto type = [&](U id) -> U { return q.node(id).owner == n.owner ? prev[id] : 0; };
    if (q.eq(n.kind, "Ty") && q.op(i, "Path"))
        return s.tag;
    if (q.eq(n.kind, "Pat") && q.op(i, "Binding") && s.tag) {
        auto stmt = q.node(n.parent).parent;
        if (q.eq(q.node(n.parent).kind, "LetStmt") && q.op(stmt, "Let")) {
            auto f = q.edges(stmt);
            auto count = q.syntax(stmt).count;
            if (count >= 2 && f[0] == i)
                return type(f[count == 3 ? 2 : 1]);
        }
        auto body = q.find(n.owner);
        if (body == q.count())
            return 0;
        auto b = q.body(body);
        if (q.syntax(b.decl).count < 2 * b.params)
            return 0;
        auto args = q.edges(b.decl);
        for (U j = 0; j < b.params; ++j)
            if (args[j * 2] == i)
                return type(args[j * 2 + 1]);
    }
    if (q.eq(n.kind, "Block") && s.count && s.low + 1 == s.count)
        return type(edges[s.low]);
    if (!q.eq(n.kind, "Expr"))
        return 0;
    if (q.op(i, "Path") && n.target == 2)
        return type(n.index);
    if (q.op(i, "Lit")) {
        if (s.tag <= U64)
            return s.tag;
        auto parent = n.parent;
        if (q.op(parent, "Binary") && q.syntax(parent).count == 2) {
            auto pair = q.edges(parent);
            U other = type(pair[pair[0] == i ? 1 : 0]);
            if (other == U32 || other == U64)
                return other;
        }
    }
    if ((q.op(i, "Block") || q.op(i, "DropTemps")) && s.count == 1)
        return type(edges[0]);
    if (q.op(i, "If") && s.count == 3 && type(edges[1]) == type(edges[2]))
        return type(edges[1]);
    if (q.op(i, "Unary") && s.count == 1 && q.eq(n.name, "Not")) {
        U t = type(edges[0]);
        if (t == Bool || t == U32 || t == U64)
            return t;
    }
    if (q.op(i, "Binary") && s.count == 2) {
        if (q.eq(n.name, "And") || q.eq(n.name, "Or") || q.eq(n.name, "Eq") || q.eq(n.name, "Ne") ||
            q.eq(n.name, "Lt") || q.eq(n.name, "Le") || q.eq(n.name, "Gt") || q.eq(n.name, "Ge"))
            return Bool;
        U a = type(edges[0]), b = type(edges[1]);
        if (a == b && (a == U32 || a == U64))
            return a;
    }
    return 0;
}

HD void infer_owner(Image q, U owner, U *types, U lane, U stride) {
    auto range = q.p + 11 + 5 * q.p[1] + 5 * owner;
    for (U step = 0; step < Sweeps; ++step) {
        auto before = types + (step % 2) * q.p[3];
        auto after = types + ((step + 1) % 2) * q.p[3];
        for (U k = lane; k < range[3]; k += stride) {
            U i = range[2] + k;
            after[i] = infer_node(q, i, before);
        }
#ifdef __CUDA_ARCH__
        __syncthreads();
#endif
    }
}
