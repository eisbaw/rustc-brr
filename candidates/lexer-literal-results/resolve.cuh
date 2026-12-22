DEVICE bool singleLiteral(const Contract &s) {
    return !s.error && !s.bound && s.arity == 1 && s.count == 7 && term(s, 0) == SharedRef &&
           term(s, 1) == StringSlice && term(s, 2) == ResultType &&
           (term(s, 3) == Char || term(s, 3) == U8) && term(s, 4) == TupleType &&
           term(s, 5) == MachineSize && term(s, 6) == SumType;
}
DEVICE bool byteCast(const Contract &s) {
    return !s.error && !s.bound && s.arity == 1 && s.count == 2 && term(s, 0) == Char &&
           term(s, 1) == U8;
}
DEVICE bool literalOwner(Resolve q, Response &r, Job &j, U b) {
    auto &body = q.a.out.body[b];
    if (body.file != 2 || !j.t.root || j.t.count > 500)
        return false;
    auto &s = r.signatures[b];
    if (body.kind == Function) {
        if (byteCast(s))
            return j.reason == Unbound;
        return j.reason == Signature && singleLiteral(s);
    }
    return body.kind == Closure && j.reason == Signature && body.parent && body.captures == 2 &&
           q.kind(body.symbol) == '|' && q.kind(body.symbol + 1) == Name &&
           q.kind(body.symbol + 2) == '|' && singleLiteral(r.signatures[body.parent]);
}
