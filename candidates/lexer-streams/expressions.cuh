// Included in flow::Builder. Values use active fields in declaration order.
// An enum's final private word holds its active length. The record constructor
// accepts this compact prefix and appends the byte length after it.
enum ValueType : U { Pair = 34, Triple, RecordValue };
#ifdef RAW_ITERATOR
#include "../lexer-iterator-source/iterator.cuh"
#endif
#ifdef RAW_ESCAPES
#include "../lexer-escapes/escape.cuh"
#endif
DEVICE U width(U t) {
#ifdef RAW_STRINGS
    if (role != None && (t == RangeType || t == ByteView || t == Position))
        return 2;
#endif
#ifdef RAW_LITERALS
    if (t == CharOutcome || t == ByteOutcome)
        return 3;
    if (t == LocalChars || t == ByteResult || t == PositionError)
        return 2;
#endif
#ifdef RAW_ESCAPES
    if (t == ScanResult || t == DigitResult || t == DigitOption)
        return 2;
#endif
#ifdef RAW_ITERATOR
    if (t == RecordValue || t == MaybeRecord)
        return 8;
    if (t == Factory || t == Environment)
        return 3;
    if (t == Suffix || t == Captured)
        return 2;
#endif
    return t >= EnumBase                    ? 8
           : t == RecordValue               ? 7
           : t == Triple                    ? 3
           : t == Pair || t == OptionalChar ? 2
                                            : 1;
}
DEVICE U sum(U origin) {
    for (U k = 0; k < g.scope.count; k++) {
        auto &shape = g.types[k];
        if (!shape.error && q.at(shape.name) == origin)
            return EnumBase + shape.name;
    }
    return 0;
}
DEVICE U output(const Contract &c, U idx) {
    U t = term(c, idx);
    if (idx + 1 == c.count) {
        if (t == SumType)
            return sum(c.types[idx].origin);
        if (t == RowType && c.types[idx].origin == s.types[s.count - 1].origin)
            return RecordValue;
        if (t == Char || t == MachineSize || t == Unit || t == Bool)
            return t;
    }
    if (t == MaybeType && idx + 2 == c.count && term(c, idx + 1) == Char)
        return OptionalChar;
    if (t == ResultType && idx + 3 == c.count && term(c, idx + 1) == Unit &&
        term(c, idx + 2) == Unit)
        return ResultType;
    if (t == TupleType && idx + 4 == c.count && term(c, idx + 1) == MachineSize &&
        term(c, idx + 2) == Bool && term(c, idx + 3) == Bool)
        return Triple;
    return 0;
}
DEVICE bool tokenSignature() {
#ifdef RAW_ESCAPES
    if (q.a.out.body[owner].file == 2)
        return escapeSignature();
#endif
#ifdef RAW_ITERATOR
    if (q.a.out.body[owner].kind == Closure || term(s, 2) == IteratorItem)
        return iteratorSignature();
#endif
#ifdef CUDA_MODULE_INDEX
    if (!g.lookup.layout)
        return false;
#else
    // Bound the private layout for every possible nested variant, including
    // values arriving via calls. Reject cycles and out-of-scope field types.
    constexpr U limit = 16;
    if (g.scope.count > limit)
        return false;
    U sizes[limit] = {};
    for (U round = 0; round < g.scope.count; round++) {
        for (U k = 0; k < g.scope.count; k++) {
            const auto &shape = g.types[k];
            if (shape.error)
                return false;
            U max = 1;
            for (U v = 0; v < shape.variants; v++) {
                auto arm = shape.arm[v];
                U n = 1;
                for (U h = arm.begin; h < arm.end; h++) {
                    U t = shape.field[h].type;
                    if (t < EnumBase) {
                        n++;
                        continue;
                    }
                    U w = 0;
                    for (U l = 0; l < g.scope.count; l++)
                        if (g.types[l].name + EnumBase == t)
                            w = sizes[l];
                    if (!w) {
                        max = 0;
                        break;
                    }
                    n += w;
                }
                if (!max)
                    break;
                if (n > 6)
                    return false;
                if (n > max)
                    max = n;
            }
            sizes[k] = max;
        }
    }
    for (U k = 0; k < g.scope.count; k++)
        if (!sizes[k])
            return false;
#endif
    if (term(s, 1) == StringSlice)
        result = output(s, 2);
    else {
        Views v{q, g, r, owner, g.jobs[owner], s, q.a.out.body[owner]};
        if (!v.fields(s.types[1].origin) || (s.arity == 2 && term(s, 3) != Char))
            return false;
        result = output(s, 2 + s.arity);
    }
    return result != 0;
}
DEVICE bool visible(U name, U first, U token) {
    if (first != token)
        return first + 2 == token && q.kind(first + 1) == Path && q.equal(first, name);
    for (U h = 0; h < g.names.count; h++) {
        U t = g.names.items[h];
        if (q.file(t) == 0 && q.word(t, "use") && q.word(t + 1, "self") && q.kind(t + 2) == Path &&
            q.equal(t + 3, name) && q.kind(t + 4) == Path && q.kind(t + 5) == '*' &&
            q.kind(t + 6) == ';')
            return true;
    }
    return false;
}
DEVICE U selectVariant(U i) {
    auto x = node(i);
    U id = 0;
#ifdef CUDA_MODULE_INDEX
    U h = Lookup::bucket(q, x.token);
    for (U ref = g.lookup.variants[h]; ref; ref = g.lookup.variantNext[ref]) {
        const auto &shape = g.types[(ref - 1) / MaxVariants];
        auto &arm = shape.arm[(ref - 1) % MaxVariants];
        if (!q.equal(arm.name, x.token) || !visible(shape.name, x.first, x.token))
            continue;
        if (id)
            return 0;
        id = ref;
    }
#else
    for (U k = 0; k < g.scope.count; k++) {
        const auto &shape = g.types[k];
        if (shape.error)
            continue;
        for (U v = 0; v < shape.variants; v++) {
            if (!q.equal(shape.arm[v].name, x.token) || !visible(shape.name, x.first, x.token))
                continue;
            if (id)
                return 0;
            id = 1 + k * MaxVariants + v;
        }
    }
#endif
    return id;
}
DEVICE U aggregate(U i) {
    auto x = node(i);
#if defined(STREAM_WARP) && defined(__CUDACC__)
    U id = j.order[i];
#else
    U id = selectVariant(i);
#endif
    if (!id)
        return 0;
    const auto &shape = g.types[(id - 1) / MaxVariants];
    U v = (id - 1) % MaxVariants;
    auto arm = shape.arm[v];
    U ty = EnumBase + shape.name;
    j.facts[i].def = q.at(arm.name);
    U n = 0;
    for (U h = x.child; h; h = next(h))
        n++;
    if (n != arm.end - arm.begin)
        return 0;
    emit(FlowCode::StartSum, i, v);
    for (U f = arm.begin; f < arm.end; f++) {
        auto field = shape.field[f];
        U found = 0;
        for (U h = x.child; h; h = next(h))
            if (node(h).op == FieldExpr && q.equal(node(h).token, field.name)) {
                if (found || type(h) != field.type)
                    return 0;
                found = h;
            }
        if (!found)
            return 0;
        j.facts[found].def = q.at(field.name);
        emit(FlowCode::AppendField, i, node(found).child, field.type >= EnumBase);
    }
    emit(FlowCode::SealSum, i);
    return ty;
}
DEVICE U tokenPath(U i) {
    auto x = node(i);
    U p = j.parent[i], name = x.token;
    if (node(p).op == CallExpr && node(p).child == i)
        return Procedure;
    if (x.first != x.last)
        return aggregate(i);
    if (node(p).op == LetExpr && next(i) && q.word(name, "usize"))
        return MachineSize;
    if (q.word(name, "self") && term(s, 1) == RowType)
        return path(i);
    U search = i;
#ifdef PARALLEL_BINDINGS
    U slot = g.jobs[owner].pc[i];
    if (slot && slot != ~0u) {
        U pat = slot / 4, field = slot % 4;
        if (field && type(pat) == Triple) {
            j.facts[i].def = q.at(node(pat).first + 1 + 2 * (field - 1));
            emit(CopyValue, i, pat, 1, field - 1);
            return field == 1 ? MachineSize : Bool;
        }
        if (!field && j.facts[pat].def) {
            j.facts[i].def = j.facts[pat].def;
            j.dest[i] = pat;
            move(i, pat);
            return type(pat);
        }
    }
    if (!slot)
        search = 0;
#endif
    for (U k = search; k && j.parent[k]; k = j.parent[k]) {
        U parent = j.parent[k];
        auto outer = node(parent);
        if (outer.op != BlockExpr && outer.op != WhileExpr && outer.op != ArmExpr)
            continue;
        U hit = 0, part = 0, def = 0;
        for (U h = outer.child; h && h != k; h = next(h)) {
            U pat = outer.op == ArmExpr ? h : node(h).op == LetExpr ? node(h).child : 0;
            if (!pat)
                continue;
            auto y = node(pat);
            if (type(pat) == Triple && q.kind(y.first) == '(') {
                for (U z = 0; z < 3; z++) {
                    U token = y.first + 1 + 2 * z;
                    if (q.equal(token, name)) {
                        hit = pat;
                        part = z;
                        def = q.at(token);
                    }
                }
            } else if (j.facts[pat].def) {
                U token = y.first;
                if (outer.op == WhileExpr)
                    token += 2;
                else if (outer.op == ArmExpr)
                    token += j.dest[pat];
                else
                    token += q.word(token, "mut");
                if (q.equal(token, name)) {
                    hit = pat;
                    def = q.at(token);
                }
            }
        }
        if (!hit)
            continue;
        j.facts[i].def = def;
        if (type(hit) == Triple && q.kind(node(hit).first) == '(') {
            emit(CopyValue, i, hit, 1, part);
            return part ? Bool : MachineSize;
        }
        j.dest[i] = hit;
        move(i, hit);
        return type(hit);
    }
    U binding = q.a.resolved[name];
    if (binding && q.at(binding) == s.binding[0] && term(s, 1) == StringSlice) {
        j.facts[i].def = s.binding[0];
        return StringSlice;
    }
    if (binding && s.arity == 2 && q.at(binding) == s.binding[1]) {
        j.facts[i].def = s.binding[1];
        emit(front::Parameter, i, 1);
        return Char;
    }
    return aggregate(i);
}
DEVICE U tokenCall(U i) {
    auto x = node(i);
    U a = x.child, b = next(a), c = next(b), k = j.order[i];
    if (x.op == MethodCall) {
        if (!b && type(a) == OptionalChar && q.word(x.token, "unwrap")) {
            emit(FlowCode::Nonempty, 0, a);
            emit(UnwrapChar, i, a);
            return Char;
        }
        if (!b && type(a) == ResultType && q.word(x.token, "is_err")) {
            emit(CopyValue, i, a, 1);
            return Bool;
        }
        // Only a release debug assertion can inspect the input slice here.
        if (!b && type(a) == StringSlice && q.word(x.token, "is_empty") &&
            node(j.parent[i]).op == Unary && node(j.parent[j.parent[i]]).op == MacroExpr)
            return Bool;
        if (type(a) == Char && b && !c && q.word(x.token, "is_digit") && node(b).op == Lit &&
            type(b) == MachineSize && j.facts[b].value == 10) {
            emit(FlowCode::DecimalDigit, i, a);
            return Bool;
        }
        if (!k || k == owner || c || type(a) != CursorView)
            return 0;
        auto &sig = r.signatures[k];
        if (sig.arity != 1 + U(bool(b)) || (b && type(b) != term(sig, 3)))
            return 0;
        bool temporary = node(a).op == CallExpr;
        if (!temporary && !q.word(node(a).token, "self"))
            return 0;
        if (temporary && b)
            return 0;
        j.facts[i].def = q.at(q.a.out.body[k].symbol);
        emit(Dispatch, i, temporary ? a : b, temporary ? 3 : 0, k);
        return output(sig, 3 + U(bool(b)));
    }
    if (node(a).first == node(a).last)
        return call(i);
    if (!k || k == owner || !b || next(c))
        return 0;
    auto &sig = r.signatures[k];
    if (sig.error || sig.bound)
        return 0;
    j.facts[a].def = q.at(q.a.out.body[k].symbol);
    if (!c && type(b) == StringSlice && sig.arity == 1 && sig.count == 4 &&
        term(sig, 0) == SharedRef && term(sig, 1) == StringSlice && term(sig, 3) == ErasedLife) {
        emit(Dispatch, i, 0, 0, k);
        return CursorView;
    }
    if (c && sig.arity == 2 && sig.count == 3 && term(sig, 0) == SumType &&
        term(sig, 1) == MachineSize && type(b) == sum(sig.types[0].origin) &&
        type(c) == MachineSize && output(sig, 2) == RecordValue) {
        U ins = emit(Dispatch, i, b, 2, k);
        j.ir[ins].next = c;
        return RecordValue;
    }
    return 0;
}
DEVICE void miss(U arm, U test, U part, U lo, U hi) {
    U ins = emit(lo == hi ? FlowCode::Miss : FlowCode::MissRange, test, lo, hi, j.cont[arm]);
    j.ir[ins].next = part;
    j.cont[arm] = ins;
}
DEVICE U tokenPattern(U i) {
    U arm = j.parent[i], parent = j.parent[arm], test = node(parent).child;
    auto x = node(i);
    U t = x.first, bind = 0, part = 0;
    bool more = q.kind(x.last + 1) == '|';
    bool guard = q.word(node(next(i)).token, "if");
    if (x.op == Wildcard) {
        if (i != node(arm).child || more || guard || next(arm))
            return 0;
        j.dest[parent] = 3;
    } else if (type(test) == OptionalChar) {
        if (q.word(t, "None") && x.last == t) {
            miss(arm, test, 0, 0, 0);
            if (!guard)
                j.dest[parent] |= 1;
        } else if (q.word(t, "Some") && x.last == t + 3 && q.kind(t + 1) == '(' &&
                   q.kind(t + 3) == ')') {
            miss(arm, test, 0, 1, 1);
            U val = 0;
            if (q.word(t + 2, "_")) {
                if (!guard)
                    j.dest[parent] |= 2;
            } else if (front::literal(q, t + 2, val) == Char)
                miss(arm, test, 1, val, val);
#ifdef RAW_ESCAPES
            else if (result == ScanResult && q.kind(t + 2) == Name && !next(arm) && !guard) {
                bind = t + 2;
                part = 1;
                j.dest[parent] |= 2;
            }
#endif
            else
                return 0;
        } else
            return 0;
    } else if (type(test) == Pair) {
        if (x.last != t + 4 || q.kind(t) != '(' || q.kind(t + 2) != ',' || q.kind(x.last) != ')')
            return 0;
        for (U k = 0; k < 2; k++) {
            U token = t + 1 + 2 * k, val = 0;
            if (q.word(token, "_"))
                continue;
            if (front::literal(q, token, val) == Char)
                miss(arm, test, k, val, val);
            else if (!bind && q.kind(token) == Name && guard) {
                bind = token;
                part = k;
            } else
                return 0;
        }
    } else if (type(test) == Char) {
        U lo = 0, hi = 0;
        if (t + 2 <= x.last && q.kind(t + 1) == '@' && q.kind(t) == Name) {
            bind = t;
            t += 2;
        }
        if (front::literal(q, t, lo) == Char || constant(t, lo)) {
            hi = lo;
            if (t < x.last && (x.last != t + 2 || !q.word(t + 1, "..=") ||
                               front::literal(q, t + 2, hi) != Char || hi < lo))
                return 0;
            miss(arm, test, 0, lo, hi);
        }
#ifdef RAW_ESCAPES
        else if ((result == ScanResult
#ifdef RAW_STRINGS
                  || role == Scanner
#endif
                  ) && t == x.last && q.kind(t) == Name && !guard && !next(arm) &&
                 !bind) {
            bind = t;
            j.dest[parent] = 3;
        }
#endif
        else if (t == x.last && q.kind(t) == Name && guard && !bind)
            bind = t;
        else
            return 0;
    } else
        return 0;
    if (bind) {
        if (more || i != node(arm).child)
            return 0;
        j.facts[i].def = q.at(bind);
        j.dest[i] = bind - x.first;
        emit(CopyValue, i, test, 1, part);
    }
    // A successful alternative skips the remaining alternatives. Failures
    // of the last one and of its guard are patched at the end of the arm.
    if (more) {
        j.dest[arm] = emit(Jump, 0, 0, 0, j.dest[arm]);
        patch(arm);
    } else {
        while (j.dest[arm]) {
            auto &target = j.ir[j.dest[arm]].target;
            j.dest[arm] = target;
            target = j.nir;
        }
    }
    return Char;
}
DEVICE bool joinValue(U parent, U value) {
    U t = value ? type(value) : U(Unit);
    if (t == Never)
        return true;
    if (type(parent) && type(parent) != t)
        return false;
    j.facts[parent].type = t;
    if (value)
        move(parent, value);
    return true;
}
DEVICE U tokenEnd(U i) {
#ifdef RAW_ESCAPES
    if (q.a.out.body[owner].file == 2) {
        U value = escapeExpr(i);
        if (value != ~0u)
            return value;
    }
#endif
#ifdef RAW_ITERATOR
    U value = iteratorExpr(i);
    if (value != ~0u)
        return value;
#endif
    auto x = node(i);
    U p = j.parent[i], a = x.child, b = next(a), c = next(b), t = x.token, last = j.tail[i];
    if (node(p).op == ArmExpr && next(i) && !q.word(t, "if"))
        return tokenPattern(i);
    switch (x.op) {
    case PathExpr:
        return tokenPath(i);
    case MethodCall:
    case CallExpr:
        return tokenCall(i);
    case FieldExpr:
        return a && !b && node(p).op == StructExpr ? type(a) : 0;
    case StructExpr:
        return aggregate(i);
    case LetExpr: {
        if (node(p).op == WhileExpr)
            return init(i, a, b);
        auto pat = node(a);
        if (!b || next(c) || pat.op != PatternExpr || type(last) == Never || type(last) == Unit)
            return 0;
        if (c &&
            (node(b).op != PathExpr || !q.word(node(b).token, "usize") || type(c) != MachineSize))
            return 0;
        if (q.kind(pat.first) == '(') {
            if (type(last) != Triple || pat.last != pat.first + 6 || q.kind(pat.last) != ')')
                return 0;
            for (U k = 1; k < 6; k++)
                if (q.kind(pat.first + k) != (k % 2 ? U(Name) : U(',')))
                    return 0;
        } else if (pat.first + q.word(pat.first, "mut") != pat.last || q.kind(pat.last) != Name)
            return 0;
        j.facts[a] = {type(last), 0, q.at(pat.last)};
        move(a, last);
        return Unit;
    }
    case TupleExpr:
        if (!a)
            return Unit;
        if (!b || next(c))
            return 0;
        emit(FlowCode::Part, i, a, 0);
        emit(FlowCode::Part, i, b, 1);
        if (!c && type(a) == Char && type(b) == Char)
            return Pair;
        if (c && type(a) == MachineSize && type(b) == Bool && type(c) == Bool) {
            emit(FlowCode::Part, i, c, 2);
            return Triple;
        }
        return 0;
    case Binary:
        if (!c && b && type(a) == type(b) && (type(a) == Char || type(a) == MachineSize) &&
            (q.word(t, "<=") || q.kind(t) == '>')) {
            emit(q.kind(t) == '>' ? Gt : Le, i, a, b);
            return Bool;
        }
        break;
    case BreakExpr:
        while (p && node(p).op != LoopExpr && node(p).op != WhileExpr)
            p = j.parent[p];
        if (!p || b || (a && node(p).op != LoopExpr) || !joinValue(p, a))
            return 0;
        defer(p);
        return Never;
    case LoopExpr:
        if (!a || b || (type(a) != Unit && type(a) != Never))
            return 0;
        emit(Jump, 0, 0, 0, j.entry[i]);
        patch(i);
        return type(i) ? type(i) : U(Never);
    case ArmExpr:
        if (!b || !joinValue(p, last))
            return 0;
        if (next(i))
            defer(p);
        patch(i);
        return Unit;
    case MatchExpr:
        if (!b || j.dest[i] != 3)
            return 0;
        patch(i);
        return type(i) ? type(i) : U(Never);
    }
    return ~0u;
}
