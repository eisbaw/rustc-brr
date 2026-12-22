// The map_err closure captures both the original slice and the live suffix.
// Materialize their lengths at invocation, after the mutable call returns.
enum LiteralType : U {
    CharOutcome = 49,
    ByteOutcome,
    PositionError,
    LocalChars,
    BorrowChars,
    ByteMapper,
    OffsetMapper,
    ByteResult,
    AssertionMessage,
    CapturedStrLen,
    CapturedCharsLen
};
U localChars = 0;
DEVICE bool literalSignature() {
    auto &body = q.a.out.body[owner];
    if (byteCast(s)) {
        result = U8;
        return true;
    }
    auto &sig = body.kind == Closure ? r.signatures[body.parent] : s;
    if (!singleLiteral(sig))
        return false;
    errorDef = sig.types[6].origin;
    result = body.kind == Closure ? PositionError : term(sig, 3) == U8 ? ByteOutcome : CharOutcome;
    return true;
}
DEVICE U offsetExpr(U i) {
    auto x = node(i);
    U a = x.child, b = next(a), t = x.token;
    auto &body = q.a.out.body[owner];
    auto &parent = r.signatures[body.parent];
    switch (x.op) {
    case PathExpr: {
        U def = q.a.resolved[t];
        if (!def || x.first != x.last)
            return 0;
        j.facts[i].def = q.at(def);
        if (def == body.symbol + 1) {
            emit(FlowCode::FrameField, i, 2);
            return ErrorTag;
        }
        if (q.a.nodes[def].body != body.parent)
            return 0;
        if (q.at(def) == parent.binding[0]) {
            emit(FlowCode::FrameField, i, 0);
            return CapturedStrLen;
        }
        if (q.a.nodes[def].role == Local && q.word(def - 1, "mut")) {
            emit(FlowCode::FrameField, i, 1);
            return CapturedCharsLen;
        }
        return 0;
    }
    case MethodCall: {
        if (!a || b)
            return 0;
        if (type(a) == CapturedStrLen && q.word(t, "len")) {
            emit(CopyValue, i, a, 1);
            return MachineSize;
        }
        if (type(a) == CapturedCharsLen && q.word(t, "as_str")) {
            emit(CopyValue, i, a, 1);
            return CapturedStrLen;
        }
        return 0;
    }
    case TupleExpr:
        if (type(a) != MachineSize || type(b) != ErrorTag || next(b))
            return 0;
        emit(FlowCode::Part, i, a, 0);
        emit(FlowCode::Part, i, b, 1);
        return PositionError;
    case Lit:
        return literal(i);
    case Binary:
        if (type(a) != MachineSize || type(b) != MachineSize || next(b) ||
            (q.kind(t) != '-' && q.kind(t) != '+'))
            return 0;
        emit(q.kind(t) == '-' ? Sub : Add, i, a, b);
        return MachineSize;
    default:
        return 0;
    }
}
DEVICE U castExpr(U i) {
    auto x = node(i);
    U p = j.parent[i], a = x.child, b = next(a), t = x.token;
    switch (x.op) {
    case PathExpr: {
        if (node(p).op == Cast && node(p).child != i)
            return q.word(t, "u8") ? U8 : q.word(t, "u32") ? U32 : Unknown;
        if (x.first != x.last)
            return x.first + 2 == t && q.word(x.first, "u8") && q.kind(t - 1) == Path &&
                           q.word(t, "max_value")
                       ? Procedure
                       : 0;
        U def = q.a.resolved[t];
        if (def && q.at(def) == s.binding[0]) {
            j.facts[i].def = s.binding[0];
            emit(front::Parameter, i, 1);
            return Char;
        }
        return tokenPath(i);
    }
    case CallExpr:
        if (type(a) != Procedure || b)
            return 0;
        emit(ConstantValue, i, 255);
        return U8;
    case Cast:
        if (!b || next(b))
            return 0;
        if (type(b) == U32 && (type(a) == Char || type(a) == U8)) {
            move(i, a);
            return U32;
        }
        if (type(b) == U8 && type(a) == U32) {
            emit(Narrow, i, a);
            return U8;
        }
        return 0;
    case Lit:
        return q.kind(t) == String ? U(AssertionMessage) : 0u;
    case MacroExpr:
        if (!q.word(t, "assert") || type(a) != Bool || type(b) != AssertionMessage || next(b))
            return 0;
        // Invalid narrowing traps. There is no panic unwinder in this ABI.
        emit(FlowCode::Nonempty, 0, a);
        return Unit;
    case Binary:
        if (type(a) != U32 || type(b) != U32 || next(b) || !q.word(t, "<="))
            return 0;
        emit(Le, i, a, b);
        return Bool;
    case LetExpr:
    case PatternExpr:
    case BlockExpr:
        return ~0u;
    default:
        return 0;
    }
}
DEVICE U literalEntry(U i) {
    auto x = node(i);
    U p = j.parent[i], a = x.child, b = next(a), c = next(b), t = x.token, k = j.order[i];
    switch (x.op) {
    case PathExpr: {
        if (x.first != x.last) {
            U ty = nominal(q, g.scope, x.first);
            if (!ty || x.first + 2 != t || q.kind(t - 1) != Path)
                return 0;
            auto shape = get(g, ty - EnumBase);
            if (!shape || shape->error || shape->fields)
                return 0;
            for (U h = 0; h < shape->variants; h++) {
                auto arm = shape->arm[h];
                if (q.equal(arm.name, t)) {
                    j.facts[i].def = q.at(arm.name);
                    j.facts[i].value = q.at(shape->name);
                    emit(ConstantValue, i, h);
                    return ModeTag;
                }
            }
            return 0;
        }
        U def = q.a.resolved[t];
        if (def && q.at(def) == s.binding[0]) {
            j.facts[i].def = s.binding[0];
            emit(FlowCode::ReadCapture, i);
            return StringSlice;
        }
        if (def && localChars && q.at(def) == j.facts[localChars].def) {
            j.facts[i].def = q.at(def);
            return LocalChars;
        }
        if (def)
            return 0;
        if (node(p).op == CallExpr && node(p).child == i)
            return Procedure;
        if (node(p).op == MethodCall) {
            k = escapeTarget(q, g, r, owner, g.jobs[owner], x);
            if (!k || !byteCast(r.signatures[k]))
                return 0;
            j.order[i] = k;
            j.facts[i].def = q.at(q.a.out.body[k].symbol);
            return ByteMapper;
        }
        return 0;
    }
    case PatternExpr:
    case BlockExpr:
        return ~0u;
    case LetExpr:
        if (localChars || !a || !b || c || type(b) != LocalChars || !q.word(node(a).first, "mut") ||
            node(a).last != node(a).first + 1 || q.kind(node(a).last) != Name)
            return 0;
        localChars = a;
        j.facts[a] = {LocalChars, 0, q.at(node(a).last)};
        move(a, b);
        return Unit;
    case BorrowExpr:
        if (!localChars || b || type(a) != LocalChars || !q.word(t + 1, "mut") ||
            j.facts[a].def != j.facts[localChars].def)
            return 0;
        return BorrowChars;
    case CallExpr: {
        if (!k || type(a) != Procedure || type(b) != BorrowChars || type(c) != ModeTag || next(c))
            return 0;
        auto &callee = r.signatures[k];
        if (!scanSignature(callee) || callee.arity != 2 ||
            callee.types[3].origin != j.facts[c].value || callee.types[6].origin != errorDef)
            return 0;
        j.facts[a].def = q.at(q.a.out.body[k].symbol);
        emit(FlowCode::Part, localChars, c, 2);
        emit(Dispatch, i, localChars, 3, k);
        return ScanResult;
    }
    case ClosureExpr: {
        if (!k || !localChars)
            return 0;
        auto &closure = q.a.out.body[k];
        if (closure.kind != Closure || closure.parent != owner || closure.captures != 2 ||
            q.kind(closure.symbol) != '|' || q.kind(closure.symbol + 1) != Name ||
            q.kind(closure.symbol + 2) != '|')
            return 0;
        U mask = 0;
        for (U h = closure.value; h <= closure.last; h++) {
            U def = q.a.resolved[h];
            if (def && q.a.nodes[def].body == owner) {
                if (q.at(def) == s.binding[0])
                    mask |= 1;
                if (q.at(def) == j.facts[localChars].def)
                    mask |= 2;
            }
        }
        if (mask != 3)
            return 0;
        j.facts[i].def = q.at(t);
        return OffsetMapper;
    }
    case MethodCall: {
        if (!b && type(a) == StringSlice && q.word(t, "chars")) {
            emit(CopyValue, i, a, 2);
            return LocalChars;
        }
        if (c || !b)
            return 0;
        if (q.word(t, "map") && type(a) == ScanResult && type(b) == ByteMapper) {
            move(i, a);
            defer(i, BranchTrue, a);
            emit(CopyValue, b, a, 1, 1);
            emit(Dispatch, b, b, 0, j.order[b]);
            emit(FlowCode::Part, i, b, 1);
            patch(i);
            return ByteResult;
        }
        if (!q.word(t, "map_err") || type(b) != OffsetMapper ||
            type(a) != (result == CharOutcome ? U(ScanResult) : U(ByteResult)))
            return 0;
        emit(CopyValue, i, a, 2);
        emit(FlowCode::ZeroPart, i, 0, 2);
        defer(i, IfZero, a);
        emit(FlowCode::FrameField, b, 1);
        emit(FlowCode::SetField, b, localChars, 1, 1);
        emit(FlowCode::SetField, b, a, 1, 2);
        // Consume both captures and the error before reusing the place.
        emit(Dispatch, b, b, 3, j.order[b]);
        emit(FlowCode::SetField, i, b, 0, 1);
        emit(FlowCode::SetField, i, b, 1, 2);
        patch(i);
        return result;
    }
    default:
        return 0;
    }
}
