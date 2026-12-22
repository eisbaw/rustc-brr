// Specializations live entirely in the device builder. Callback state is
// passed to the generated program at run time, never to the compiler.
enum StringValue : U { Position = 60, Callback, ByteView, CallbackAdapter };
enum StringRole : U { None, Entry, Adapter, Scanner, Skip };
StringRole role = None;
DEVICE bool stringSignature(const Contract &sig, bool child) {
    if (skipContract(sig) && !child) {
        role = Skip;
    } else {
        if (!callbackContract(sig))
            return false;
        role = child ? Adapter : sig.bound == 6 ? Scanner : Entry;
        errorDef = sig.types[sig.count - 1].origin;
        if (role == Scanner)
            modeDef = sig.types[2].origin;
    }
    result = Unit;
    return true;
}
DEVICE U stringPath(U i) {
    auto x = node(i);
    U t = x.token, p = j.parent[i], def = q.a.resolved[t];
    if (x.first != x.last)
        return role == Entry ? literalEntry(i) : role == Scanner ? errorArm(i) : 0;
    if (role == Adapter) {
        auto &body = q.a.out.body[owner];
        if (def && q.a.nodes[def].body == body.parent &&
            q.at(def) == r.signatures[body.parent].binding[1]) {
            j.facts[i].def = q.at(def);
            return Callback;
        }
        if (def && (def == body.symbol + 1 || def == body.symbol + 3)) {
            j.facts[i].def = q.at(def);
            bool range = def == body.symbol + 1;
            emit(FlowCode::FrameField, i, range ? 1 : 3);
            emit(FlowCode::FrameField, i, range ? 2 : 4, 1);
            return range ? U(RangeType) : U(ScanResult);
        }
        if (!def && node(p).op == MethodCall)
            return literalEntry(i);
        return 0;
    }
    if (def && q.at(def) == s.binding[0]) {
        j.facts[i].def = q.at(def);
        if (role == Skip)
            return CharInput;
        emit(FlowCode::ReadCapture, i);
        return Suffix;
    }
    if (def && role != Skip && q.at(def) == s.binding[s.arity - 1]) {
        j.facts[i].def = q.at(def);
        return Callback;
    }
    if (def && role == Scanner && q.at(def) == s.binding[1]) {
        j.facts[i].def = q.at(def);
        emit(FlowCode::ScanMode, i);
        return ModeTag;
    }
    return tokenPath(i);
}
DEVICE U stringCall(U i) {
    auto x = node(i);
    U a = x.child, b = next(a), c = next(b), d = next(c), k = j.order[i];
    if (type(a) == Callback) {
        bool adapter = role == Adapter;
        if ((!adapter && role != Scanner) || type(b) != RangeType ||
            type(c) != (adapter ? U(ByteResult) : U(ScanResult)) || d)
            return 0;
        emit(FlowCode::InvokeCallback, i, b, c, adapter);
        return Unit;
    }
    if (type(a) != Procedure || !b)
        return 0;
    if (!k)
        return role == Scanner ? escapeCall(i) : 0;
    auto &fn = r.signatures[k];
    j.facts[a].def = q.at(q.a.out.body[k].symbol);
    if (role == Entry) {
        if (!callbackContract(fn) || fn.bound != 6 || type(b) != Suffix || type(c) != ModeTag ||
            fn.types[2].origin != j.facts[c].value || fn.types[12].origin != errorDef ||
            type(d) != Callback || next(d))
            return 0;
        bool adapt = term(s, 10) == U8;
        if (adapt != (node(d).op == BorrowExpr))
            return 0;
        emit(FlowCode::Part, b, c, 2);
        emit(FlowCode::PrepareCallback, b, adapt ? node(d).child : 0);
        emit(Dispatch, i, b, 3, k);
        return Unit;
    }
    if (role != Scanner || !localChars)
        return 0;
    if (!c && type(b) == BorrowChars && skipContract(fn) && q.a.out.body[k].parent == owner) {
        emit(Dispatch, i, localChars, 3, k);
        return Unit;
    }
    if (type(b) == Char && type(c) == BorrowChars && type(d) == ModeTag && !next(d) &&
        scanSignature(fn) && fn.arity == 3 && fn.types[4].origin == modeDef &&
        fn.types[7].origin == errorDef) {
        emit(FlowCode::Part, localChars, d, 2);
        U call = emit(Dispatch, i, localChars, FlowCode::WithScalar, k);
        j.ir[call].next = b;
        return ScanResult;
    }
    return 0;
}
DEVICE U skipMethod(U i) {
    auto x = node(i);
    U a = x.child, b = next(a), t = x.token;
    if (next(b))
        return 0;
    if (!b && type(a) == CharInput && q.word(t, "as_str")) {
        emit(FlowCode::ReadCapture, i);
        return Suffix;
    }
    if (!b && type(a) == Suffix && q.word(t, "bytes")) {
        emit(CopyValue, i, a, 2);
        return ByteView;
    }
    if (type(a) == ByteView && type(b) == Procedure && node(b).op == ClosureExpr && j.order[b] &&
        q.word(t, "position")) {
        // Offset in part 0, found flag in part 1. Never call the predicate at EOF.
        emit(ConstantValue, i, 0);
        U head = j.nir;
        emit(FlowCode::ByteAt, b, a, i);
        defer(i, IfZero, b);
        emit(UnwrapChar, b, b);
        emit(Dispatch, b, b, 1, j.order[b]);
        defer(i, BranchTrue, b);
        emit(FlowCode::Increment, i, i);
        emit(Jump, 0, 0, 0, head);
        patch(i);
        emit(FlowCode::Part, i, b, 1);
        return Position;
    }
    if (type(a) == Position && type(b) == MachineSize && q.word(t, "unwrap_or")) {
        emit(CopyValue, i, a, 1);
        emit(CopyValue, a, a, 1, 1);
        defer(i, BranchTrue, a);
        move(i, b);
        patch(i);
        return MachineSize;
    }
    return 0;
}
DEVICE U stringMethod(U i) {
    auto x = node(i);
    U a = x.child, b = next(a), t = x.token;
    if (role == Adapter)
        return literalEntry(i);
    if (!b && type(a) == Suffix) {
        if (q.word(t, "len")) {
            emit(CopyValue, i, a, 1, 1);
            return MachineSize;
        }
        if (q.word(t, "chars")) {
            emit(CopyValue, i, a, 2);
            return LocalChars;
        }
    }
    if (role == Skip)
        return skipMethod(i);
    if (role != Scanner || b)
        return 0;
    if (type(a) == LocalChars) {
        U slot = j.dest[a] ? j.dest[a] : a;
        if (q.word(t, "as_str")) {
            emit(CopyValue, i, slot, 2);
            return Suffix;
        }
        if (q.word(t, "clone")) {
            emit(CopyValue, i, slot, 2);
            return LocalChars;
        }
        if (q.word(t, "next")) {
            emit(FlowCode::LocalNext, i, slot);
            return OptionalChar;
        }
        return 0;
    }
    if (type(a) == Char && q.word(t, "len_utf8")) {
        emit(FlowCode::Utf8Width, i, a);
        return MachineSize;
    }
    return escapeCall(i);
}
DEVICE U stringExpr(U i) {
    auto x = node(i);
    U p = j.parent[i], a = x.child, b = next(a), c = next(b), t = x.token, k = j.order[i];
    if (node(p).op == ArmExpr && next(i) && !q.word(t, "if"))
        return tokenPattern(i);
    switch (x.op) {
    case PathExpr:
        return stringPath(i);
    case CallExpr:
        return stringCall(i);
    case MethodCall:
        return stringMethod(i);
    case MacroExpr:
        if (!q.word(t, "assert") || type(a) != Bool || b)
            return 0;
        emit(FlowCode::Nonempty, 0, a);
        return Unit;
    case ClosureExpr: {
        if (!k)
            return 0;
        auto &child = q.a.out.body[k];
        if (child.kind != Closure || child.parent != owner || child.symbol != t)
            return 0;
        j.facts[i].def = q.at(t);
        if (role == Skip && child.captures == 0 && q.kind(t) == '|' && q.kind(t + 2) == '|')
            return Procedure;
        if (role != Entry || term(s, 10) != U8 || child.captures != 1)
            return 0;
        emit(Dispatch, i, 0, FlowCode::FunctionAddress, k);
        return CallbackAdapter;
    }
    case BorrowExpr:
        if (!a || b || q.kind(t) != '&' || !q.word(t + 1, "mut"))
            return 0;
        if (role == Entry && type(a) == CallbackAdapter)
            return Callback;
        if (role == Scanner && type(a) == LocalChars && localChars && j.dest[a] == localChars)
            return BorrowChars;
        return 0;
    case LetExpr:
        if (type(b) == LocalChars) {
            if (role != Scanner || localChars || c || node(a).last != node(a).first + 1 ||
                !q.word(node(a).first, "mut") || q.kind(node(a).last) != Name)
                return 0;
            localChars = a;
        }
        break;
    case PatternExpr:
        // A nested item is a separate owner and has no runtime value.
        if (node(p).op == BlockExpr && q.word(x.first, "fn")) {
            for (U h = 1; h <= q.a.out.bodies; h++) {
                auto &child = q.a.out.body[h];
                if (child.parent == owner && child.symbol == x.first + 1 &&
                    skipContract(r.signatures[h])) {
                    j.facts[i].def = q.at(child.symbol);
                    return Unit;
                }
            }
            return 0;
        }
        break;
    case RangeExpr:
        if (!q.word(t, "..") || type(a) != MachineSize || c)
            return 0;
        if (b && type(b) == MachineSize && role == Scanner) {
            emit(FlowCode::Part, i, a, 0);
            emit(FlowCode::Part, i, b, 1);
            return RangeType;
        }
        if (!b && role == Skip) {
            move(i, a);
            return RangeType;
        }
        return 0;
    case IndexExpr:
        if (role != Skip || type(a) != Suffix || type(b) != RangeType || c)
            return 0;
        emit(FlowCode::SliceFrom, i, a, b);
        return Suffix;
    case Unary:
        if (role == Skip && q.kind(t) == '*' && type(a) == CharInput && !b)
            return BorrowChars;
        break;
    case AssignExpr:
        if (role != Skip || q.kind(t) != '=' || type(a) != BorrowChars || type(b) != LocalChars ||
            c)
            return 0;
        emit(FlowCode::WriteCapture, 0, b);
        return Unit;
    case Binary:
        if (type(a) == MachineSize && type(b) == MachineSize && !c &&
            (q.kind(t) == '-' || q.kind(t) == '+')) {
            emit(q.kind(t) == '-' ? Sub : Add, i, a, b);
            return MachineSize;
        }
        break;
    case ContinueExpr:
        if (a)
            return 0;
        while (p && node(p).op != WhileExpr)
            p = j.parent[p];
        if (!p)
            return 0;
        emit(Jump, 0, 0, 0, j.entry[p]);
        return Never;
    }
    return ~0u;
}
