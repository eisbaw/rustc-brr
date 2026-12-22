// Specialize an impl Iterator<Item=R> built with std::iter::from_fn over a
// single moved &str binding. The anonymous owner borrows the capture mutably
// for one call. No reference into that state may escape in the item.
enum IteratorType : U { Factory = 37, Environment, Captured, Suffix, MaybeRecord };
DEVICE bool iteratorSignature() {
    auto &body = q.a.out.body[owner];
    bool child = body.kind == Closure;
    U parent = child ? body.parent : owner;
    auto &fn = q.a.out.body[parent];
    auto &sig = r.signatures[parent];
    if (fn.kind != Function || sig.error || sig.bound || sig.arity != 1 || sig.count != 4 ||
        term(sig, 0) != SharedRef || term(sig, 1) != StringSlice || term(sig, 2) != IteratorItem ||
        term(sig, 3) != RowType || !q.word(fn.params + 1, "mut") ||
        sig.binding[0] != q.at(fn.params + 2) || !q.word(fn.value - 1, "'_"))
        return false;
    if (child &&
        (!q.word(body.symbol - 1, "move") || !q.word(body.symbol, "||") || body.captures != 1))
        return false;
    result = child ? MaybeRecord : Factory;
    return true;
}
DEVICE U factoryExpr(U i) {
    auto x = node(i);
    U a = x.child, b = next(a);
    if (x.op == BlockExpr)
        return ~0u;
    if (x.op == PathExpr && x.first + 4 == x.token && q.word(x.first, "std") &&
        q.kind(x.first + 1) == Path && q.word(x.first + 2, "iter") && q.kind(x.first + 3) == Path &&
        q.word(x.token, "from_fn"))
        return Procedure;
    if (x.op == ClosureExpr) {
        for (U k = 1; k <= q.a.out.bodies; k++) {
            const auto &child = q.a.out.body[k];
            if (child.kind == Closure && child.parent == owner && x.token == child.symbol &&
                child.captures == 1 && q.word(child.symbol - 1, "move") &&
                q.word(child.symbol, "||")) {
                j.facts[i].def = q.at(child.symbol);
                // Keep a dependency edge to the function value even though
                // constructing the iterator does not invoke it.
                emit(Dispatch, i, 0, FlowCode::FunctionAddress, k);
                return Environment;
            }
        }
    }
    if (x.op == CallExpr && type(a) == Procedure && type(b) == Environment && !next(b)) {
        move(i, b);
        return Factory;
    }
    return 0;
}
DEVICE U iteratorExpr(U i) {
    if (result == Factory)
        return factoryExpr(i);
    if (result != MaybeRecord)
        return ~0u;
    auto &body = q.a.out.body[owner];
    auto &sig = r.signatures[body.parent];
    auto x = node(i);
    U a = x.child, b = next(a), t = x.token, p = j.parent[i];
    switch (x.op) {
    case PathExpr: {
        if (x.first != x.last)
            return 0;
        U def = q.a.resolved[t];
        if (def && q.at(def) == sig.binding[0] && q.a.nodes[def].body == body.parent) {
            j.facts[i].def = q.at(def);
            emit(FlowCode::ReadCapture, i);
            return Captured;
        }
        if (!def && q.word(t, "None")) {
            emit(FlowCode::Absent, i);
            return MaybeRecord;
        }
        if (node(p).op == CallExpr && node(p).child == i && !def)
            return Procedure;
        if (!def || q.a.nodes[def].body != owner)
            return 0;
        U ty = tokenPath(i);
        return j.facts[i].def == q.at(def) ? ty : 0;
    }
    case MethodCall:
        if (!a || b || type(a) != Captured)
            return 0;
        if (q.word(t, "len")) {
            emit(CopyValue, i, a, 1, 1);
            return MachineSize;
        }
        if (q.word(t, "is_empty")) {
            emit(FlowCode::EmptySlice, i, a);
            return Bool;
        }
        return 0;
    case CallExpr: {
        if (type(a) != Procedure || !b || next(b))
            return 0;
        U k = j.order[i];
        if (!k && q.word(node(a).token, "Some") && type(b) == RecordValue) {
            move(i, b);
            return MaybeRecord;
        }
        if (!k || type(b) != Captured)
            return 0;
        auto &callee = r.signatures[k];
        if (callee.error || callee.bound || callee.arity != 1 || callee.count != 3 ||
            term(callee, 0) != SharedRef || term(callee, 1) != StringSlice ||
            term(callee, 2) != RowType || callee.types[2].origin != sig.types[3].origin)
            return 0;
        j.facts[a].def = q.at(q.a.out.body[k].symbol);
        emit(Dispatch, i, b, 3, k);
        return RecordValue;
    }
    case Member:
        if (type(a) != RecordValue || b)
            return 0;
        // The two-field constructor already checks (enum, usize) and
        // declaration order. Resolve this access to the second field.
        for (U k = 0; k < g.names.count; k++) {
            U h = g.names.items[k];
            if (!q.word(h, "struct") || q.at(h + 1) != sig.types[3].origin)
                continue;
            U f = h + 3;
            f += q.word(f, "pub");
            if (q.kind(f + 3) != ',')
                return 0;
            f += 4;
            f += q.word(f, "pub");
            if (!q.equal(f, t) || q.kind(f + 1) != ':' || !q.word(f + 2, "usize"))
                return 0;
            j.facts[i].def = q.at(f);
            emit(FlowCode::LastField, i, a);
            return MachineSize;
        }
        return 0;
    case RangeExpr:
        if (!a || b || type(a) != MachineSize || !q.word(t, "..") || node(a).last + 1 != t)
            return 0;
        move(i, a);
        return RangeType;
    case IndexExpr:
        if (type(a) != Captured || type(b) != RangeType || next(b))
            return 0;
        emit(FlowCode::SliceFrom, i, a, b);
        return Suffix;
    case BorrowExpr:
        if (!a || b || type(a) != Suffix || q.kind(t) != '&' || q.word(t + 1, "mut"))
            return 0;
        move(i, a);
        return Captured;
    case AssignExpr:
        if (node(a).op != PathExpr || type(a) != Captured || type(b) != Captured || next(b) ||
            j.facts[a].def != sig.binding[0] || q.kind(t) != '=')
            return 0;
        emit(FlowCode::WriteCapture, 0, b);
        return Unit;
    case BlockExpr:
    case IfExpr:
    case LetExpr:
    case ReturnExpr:
    case PatternExpr:
    case Binary:
    case Lit:
    case Unary:
        return ~0u;
    default:
        return 0;
    }
}
