// Specialize (&str, [Mode,] &mut F) where F is a synchronous
// FnMut(Range<usize>, Result<C, E>) with C = char or u8.
DEVICE bool callbackContract(const Contract &s) {
    U n = s.bound;
    if (s.error || (n != 5 && n != 6) || s.arity != n - 3 || s.count != n + 7)
        return false;
    return term(s, 0) == SharedRef && term(s, 1) == StringSlice &&
           (n == 5 || term(s, 2) == SumType) && term(s, n - 3) == UniqueRef &&
           term(s, n - 2) == ParamType && term(s, n - 1) == Unit && term(s, n) == CallbackArgs &&
           s.types[n].origin == s.types[n - 2].origin && term(s, n + 1) == TupleType &&
           term(s, n + 2) == RangeType && term(s, n + 3) == MachineSize &&
           term(s, n + 4) == ResultType &&
           (term(s, n + 5) == Char || (n == 5 && term(s, n + 5) == U8)) &&
           term(s, n + 6) == SumType;
}
DEVICE bool skipContract(const Contract &s) {
    return !s.error && !s.bound && s.arity == 1 && s.count == 4 && term(s, 0) == UniqueRef &&
           term(s, 1) == CharsType && term(s, 2) == ErasedLife && term(s, 3) == Unit;
}
DEVICE bool stringOwner(Resolve q, Response &r, Job &j, U b) {
    auto &body = q.a.out.body[b];
    if (body.file != 2 || j.reason != Signature || !j.t.root || j.t.count > 500)
        return false;
    if (body.kind == Function)
        return callbackContract(r.signatures[b]) || skipContract(r.signatures[b]);
    if (body.kind != Closure || !body.parent || body.captures != 1)
        return false;
    auto &parent = r.signatures[body.parent];
    U t = body.symbol;
    return callbackContract(parent) && term(parent, 10) == U8 && q.kind(t) == '|' &&
           q.kind(t + 1) == Name && q.kind(t + 2) == ',' && q.kind(t + 3) == Name &&
           q.kind(t + 4) == '|';
}
