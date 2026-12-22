#pragma once
#include "contracts.cuh"
#include "native.cuh"
namespace graph {
// Admit a record literal whose two fields copy the enum and word arguments.
// Resolve named initializers before laying out active fields in declaration
// order. Never infer a constructor from the method name or just the signature.
DEVICE void construct(Resolve q, Module &g, U b, Contract &c) {
    auto &j = g.jobs[b];
    auto &t = j.t;
    auto &body = q.a.out.body[b];
    if (j.reason || c.error || c.arity != 2 || c.count != 3 || c.types[0].code != SumType ||
        c.types[1].code != MachineSize || c.types[2].code != RowType)
        return;
    auto root = t.nodes[t.root];
    auto expr = t.nodes[root.child];
    if (root.op != BlockExpr || expr.op != StructExpr || expr.next || expr.token != expr.first ||
        q.kind(expr.last + 1) != '}' || t.count != 6)
        return;
    Read lookup{q, g.names, body, c, 0};
    U record = lookup.definition(expr.token);
    if (!record || q.at(record) != c.types[2].origin || q.kind(record + 1) != '{')
        return;
    U end = q.mate(record + 1), field = record + 2, sum = 0;
    for (U i = 0; i < 2; ++i) {
        field += q.word(field, "pub");
        if (q.kind(field) != Name || q.kind(field + 1) != ':' || q.kind(field + 2) != Name)
            return;
        if (!i) {
            sum = lookup.definition(field + 2);
            if (!sum || q.at(sum) != c.types[0].origin)
                return;
        } else if (!q.word(field + 2, "usize"))
            return;
        U hit = 0;
        for (U k = expr.child; k; k = t.nodes[k].next) {
            auto f = t.nodes[k];
            if (f.op != FieldExpr || !q.equal(field, f.token))
                continue;
            auto path = t.nodes[f.child];
            U binding = q.a.resolved[path.token];
            if (hit++ || path.op != PathExpr || path.first != path.token || path.next || !binding)
                return;
            if (q.at(binding) != c.binding[i]) {
                // Both parameter types are known and distinct. Other names
                // may need lookup outside this constructor grammar.
                if (q.at(binding) == c.binding[1 - i]) {
                    j.reason = TypeMismatch;
                    j.at = q.at(path.token);
                }
                return;
            }
            U type = i ? MachineSize : EnumBase + sum;
            j.facts[k] = {type, i, q.at(field)};
            j.facts[f.child] = {type, i, c.binding[i]};
        }
        if (!hit)
            return;
        field += 3;
        if (field < end && q.kind(field++) != ',')
            return;
    }
    if (field != end)
        return;
    U output = EnumBase + record;
    j.facts[root.child] = j.facts[t.root] = {output, 0, q.at(record)};
    j.sig = {body.symbol, EnumBase + sum, output, 0};
    Expansion{q, g, j, body.symbol, CloneTrait, {}, 0, true}.run(sum);
}
} // namespace graph
