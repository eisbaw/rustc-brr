// The private calling convention carries a mutable UTF-8 suffix and a
// fieldless mode in x0, the optional scalar argument in x1, and output in
// x2. Result values are pairs [is_error, active_payload].
enum EscapeType : U {
    ScanResult = 42,
    ErrorTag,
    ModeTag,
    CharInput,
    DigitOption,
    DigitResult,
    ErrorClosure
};
U modeDef = 0, errorDef = 0;
#ifdef RAW_LITERALS
#include "../lexer-literal-results/literals.cuh"
#ifdef RAW_STRINGS
#include "../lexer-string-callbacks/strings.cuh"
#endif
#endif
DEVICE bool escapeSignature() {
    auto &body = q.a.out.body[owner];
    bool child = body.kind == Closure;
    auto &sig = r.signatures[child ? body.parent : owner];
#ifdef RAW_STRINGS
    if (callbackContract(sig) || skipContract(sig))
        return stringSignature(sig, child);
#endif
#ifdef RAW_LITERALS
    if (singleLiteral(sig) || byteCast(sig))
        return literalSignature();
#endif
    if (!scanSignature(sig))
        return false;
    modeDef = sig.types[sig.count - 4].origin;
    errorDef = sig.types[sig.count - 1].origin;
    U m = sum(modeDef), e = sum(errorDef);
    if (!m || !e || m == e)
        return false;
    auto mode = get(g, m - EnumBase);
    auto error = get(g, e - EnumBase);
    if (!mode || !error || mode->fields || error->fields)
        return false;
    result = child ? ErrorTag : ScanResult;
    return true;
}
DEVICE U errorArm(U i) {
    auto x = node(i);
    if (x.token != x.first + 2 || q.kind(x.first + 1) != Path)
        return 0;
#ifdef PARALLEL_BINDINGS
    // Resolution already checked the complete qualified spelling. Verify
    // the module and the declared error type before accepting that variant.
    U id = j.order[i];
    if (id) {
        auto &shape = g.types[(id - 1) / MaxVariants];
        U tag = (id - 1) % MaxVariants;
        if (!shape.error && !shape.fields && q.file(shape.name) == q.file(x.first) &&
            q.at(shape.name) == errorDef) {
            j.facts[i].def = q.at(shape.arm[tag].name);
            emit(ConstantValue, i, tag);
            return ErrorTag;
        }
    }
#endif
    U ty = nominal(q, g.scope, x.first);
    if (!ty || q.at(ty - EnumBase) != errorDef)
        return 0;
    auto shape = get(g, ty - EnumBase);
    if (!shape || shape->error || shape->fields)
        return 0;
    for (U k = 0; k < shape->variants; k++) {
        if (q.equal(shape->arm[k].name, x.token)) {
            j.facts[i].def = q.at(shape->arm[k].name);
            emit(ConstantValue, i, k);
            return ErrorTag;
        }
    }
    return 0;
}
DEVICE U escapePath(U i) {
    auto x = node(i);
    U p = j.parent[i], t = x.token;
    if ((node(p).op == Cast && node(p).child != i) || (node(p).op == LetExpr && next(i))) {
        return q.word(t, "u8") ? U8 : q.word(t, "char") ? Char : q.word(t, "u32") ? U32 : Unknown;
    }
    if (node(p).op == CallExpr && node(p).child == i)
        return Procedure;
    if (x.first != x.last)
        return errorArm(i);
    U def = q.a.resolved[t];
    if (def) {
        if (result == ErrorTag && q.a.nodes[def].body == q.a.out.body[owner].parent) {
            j.facts[i].def = q.at(def);
            emit(front::Parameter, i, 1);
            return U32;
        }
        for (U k = 0; k < s.arity; k++)
            if (q.at(def) == s.binding[k]) {
                j.facts[i].def = q.at(def);
                if (k == s.arity - 1) {
                    emit(FlowCode::ScanMode, i);
                    return ModeTag;
                }
                if (k == s.arity - 2)
                    return CharInput;
                emit(front::Parameter, i, 1);
                return Char;
            }
    }
    return tokenPath(i);
}
DEVICE void pair(U i, U tag, U payload) {
    emit(ConstantValue, i, tag);
    emit(FlowCode::Part, i, payload, 1);
}
DEVICE U escapeCall(U i) {
    auto x = node(i);
    U a = x.child, b = next(a), c = next(b), k = j.order[i], t = x.token;
    if (x.op == MethodCall) {
        if (c)
            return 0;
        if (!b && type(a) == CharInput && q.word(t, "next")) {
            emit(FlowCode::NextScalar, i);
            return OptionalChar;
        }
        if (!b && type(a) == ModeTag && k) {
            j.facts[i].def = q.at(q.a.out.body[k].symbol);
            emit(Dispatch, i, a, 1, k);
            return Bool;
        }
        if (!b && type(a) == Char && q.word(t, "is_ascii")) {
            emit(FlowCode::Ascii, i, a);
            return Bool;
        }
        if (!b && type(a) == OptionalChar && q.word(t, "is_some")) {
            emit(CopyValue, i, a, 1);
            return Bool;
        }
        if (type(a) == Char && q.word(t, "to_digit") && b && node(b).op == Lit &&
            type(b) == MachineSize && j.facts[b].value == 16) {
            j.facts[b].type = U32;
            emit(FlowCode::DecodeHex, i, a);
            return DigitOption;
        }
        if (type(a) != OptionalChar && type(a) != DigitOption)
            return 0;
        bool lazy = q.word(t, "ok_or_else") && type(b) == ErrorClosure;
        if (!lazy && (!q.word(t, "ok_or") || type(b) != ErrorTag))
            return 0;
        defer(i, BranchTrue, a);
        if (lazy) {
            // This zero-argument closure reads a single u32, passed by
            // value at invocation. Its code executes only on None.
            U captured = next(node(a).child);
            if (node(a).op != CallExpr || !captured || type(captured) != U32 ||
                !j.facts[captured].def || j.facts[captured].def != j.facts[b].def)
                return 0;
            emit(Dispatch, b, captured, 0, j.order[b]);
        }
        pair(i, 1, b);
        U skip = emit(Jump);
        patch(i);
        emit(CopyValue, i, a, 2);
        // Option::Some has tag 1, Result::Ok has tag 0.
        emit(ConstantValue, i, 0);
        j.ir[skip].target = j.nir;
        return type(a) == OptionalChar ? ScanResult : DigitResult;
    }
    if (type(a) != Procedure || !b)
        return 0;
    auto path = node(a);
    t = path.token;
    if (path.first != path.last) {
        if (c || path.first + 4 != t || !q.word(path.first, "std") || q.kind(t - 3) != Path ||
            !q.word(t - 2, "char") || q.kind(t - 1) != Path || !q.word(t, "from_u32") ||
            type(b) != U32)
            return 0;
        emit(FlowCode::ScalarValue, i, b);
        return OptionalChar;
    }
    if (k) {
        auto &callee = r.signatures[k];
        if (callee.error || callee.bound || owner == k)
            return 0;
        j.facts[a].def = q.at(q.a.out.body[k].symbol);
        if (!c && callee.arity == 1 && callee.count == 2 && term(callee, 0) == U32 &&
            term(callee, 1) == Bool && type(b) == U32) {
            emit(Dispatch, i, b, 1, k);
            return Bool;
        }
        if (c && type(b) == Char && type(c) == CharInput && type(next(c)) == ModeTag &&
            !next(next(c)) && scanSignature(callee) && callee.arity == 3 &&
            callee.types[4].origin == modeDef && callee.types[7].origin == errorDef) {
            emit(Dispatch, i, b, 0, k);
            return ScanResult;
        }
        return 0;
    }
    if (c)
        return 0;
    if (q.word(t, "Some") && type(b) == Char) {
        pair(i, 1, b);
        return OptionalChar;
    }
    if (q.word(t, "Ok") && type(b) == Char) {
        pair(i, 0, b);
        return ScanResult;
    }
    if (q.word(t, "Err") && type(b) == ErrorTag) {
        pair(i, 1, b);
        return ScanResult;
    }
    return 0;
}
DEVICE U escapeExpr(U i) {
#ifdef RAW_STRINGS
    if (role != None)
        return stringExpr(i);
#endif
#ifdef RAW_LITERALS
    if (result == U8)
        return castExpr(i);
    if (result == PositionError)
        return offsetExpr(i);
    if (result == CharOutcome || result == ByteOutcome)
        return literalEntry(i);
#endif
    auto x = node(i);
    U a = x.child, b = next(a), c = next(b), p = j.parent[i], t = x.token;
    if (node(p).op == ArmExpr && next(i) && !q.word(t, "if"))
        return tokenPattern(i);
    switch (x.op) {
    case ClosureExpr: {
        U k = j.order[i];
        if (!k || !q.word(t, "||") || q.a.out.body[k].captures != 1)
            return 0;
        auto &closure = q.a.out.body[k];
        for (U h = closure.value; h <= closure.last; h++) {
            U def = q.a.resolved[h];
            if (def && q.a.nodes[def].body == owner) {
                j.facts[i].def = q.at(def);
                return ErrorClosure;
            }
        }
        return 0;
    }
    case PathExpr:
        return escapePath(i);
    case MethodCall:
    case CallExpr:
        return escapeCall(i);
    case TryExpr:
        if (b || (type(a) != ScanResult && type(a) != DigitResult) || result != ScanResult)
            return 0;
        defer(i, IfZero, a);
        emit(Complete, 0, a, 2);
        patch(i);
        emit(CopyValue, i, a, 1, 1);
        return type(a) == ScanResult ? Char : U32;
    case Cast:
        if (c || !b)
            return 0;
        if (type(a) == U32 && type(b) == U8) {
            emit(Narrow, i, a);
            return U8;
        }
        if ((type(a) == U8 && type(b) == Char) || (type(a) == U32 && type(b) == U32)) {
            move(i, a);
            return type(b);
        }
        return 0;
    case LetExpr:
        if (c) {
            auto pat = node(a);
            if (next(c) || type(b) != U32 || type(c) != U32 || !q.word(pat.first, "mut") ||
                pat.last != pat.first + 1 || q.kind(pat.last) != Name)
                return 0;
            j.facts[a] = {U32, 0, q.at(pat.last)};
            move(a, c);
            return Unit;
        }
        break;
    case ContinueExpr:
        if (a)
            return 0;
        while (p && node(p).op != LoopExpr && node(p).op != WhileExpr)
            p = j.parent[p];
        if (!p)
            return 0;
        emit(Jump, 0, 0, 0, j.entry[p]);
        return Never;
    case Binary:
        if (type(a) == OptionalChar && type(b) == OptionalChar && q.word(t, "!=") && !c) {
            emit(FlowCode::SameOption, i, a, b);
            return Bool;
        }
        if (type(a) == U32 && b && !c) {
            if (type(b) == MachineSize && node(b).op == Lit)
                j.facts[b].type = U32;
            if (type(b) != U32)
                return 0;
            if (q.kind(t) == '>') {
                emit(Gt, i, a, b);
                return Bool;
            }
            if (q.kind(t) == '+' || q.kind(t) == '*') {
                emit(q.kind(t) == '+' ? U(FlowCode::Sum32) : U(Mul), i, a, b);
                return U32;
            }
            return 0;
        }
        break;
    }
    return ~0u;
}
