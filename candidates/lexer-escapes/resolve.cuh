// Specialize (&mut Chars<'_>, M) and (char, &mut Chars<'_>, M)
// returning Result<char, E>. Both M and E must be fieldless enums.
DEVICE bool scanSignature(const Contract &s) {
    U n = s.arity == 3;
    return !s.error && !s.bound && s.arity == 2 + n && s.count == 7 + n &&
           (!n || term(s, 0) == Char) && term(s, n) == UniqueRef && term(s, n + 1) == CharsType &&
           term(s, n + 2) == ErasedLife && term(s, n + 3) == SumType &&
           term(s, n + 4) == ResultType && term(s, n + 5) == Char && term(s, n + 6) == SumType;
}
DEVICE bool escapeOwner(Resolve q, Response &r, Job &j, U b) {
    auto &body = q.a.out.body[b];
    if (body.file != 2 || j.reason != Signature || !j.t.root || j.t.count > 500)
        return false;
    if (body.kind == Function)
        return scanSignature(r.signatures[b]);
    return body.kind == Closure && body.parent && body.captures == 1 && q.word(body.symbol, "||") &&
           scanSignature(r.signatures[body.parent]);
}
DEVICE U escapeTarget(Resolve q, Module &g, Response &r, U b, Job &j, Expr x) {
    U name = x.op == CallExpr ? j.t.nodes[x.child].token : x.token;
    U hit = 0;
    auto &s = r.signatures[b];
    Overloads candidates{q, g, name};
    for (U k = candidates.first(); k; k = candidates.next(k)) {
        auto &f = q.a.out.body[k];
        if (f.file != 2)
            continue;
        if (x.op == ClosureExpr) {
            if (f.kind == Closure && f.parent == b && f.symbol == name)
                return k;
            continue;
        }
        if (!q.equal(f.symbol, name))
            continue;
        auto &c = r.signatures[k];
        if (x.op == MethodCall) {
            if (f.kind != Method || c.error || c.bound || c.arity != 1 || c.count != 2 ||
                term(c, 0) != SumType || term(c, 1) != Bool || s.count < 4 ||
                c.types[0].origin != s.types[s.bound == 6 ? 2 : s.count - 4].origin)
                continue;
        } else if (f.kind != Function)
            continue;
        if (hit)
            return 0;
        hit = k;
    }
    return hit;
}
