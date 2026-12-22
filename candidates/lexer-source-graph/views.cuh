#pragma once
#include "construct.cuh"

namespace graph {
// A place is either a scalar, a two-word slice/option or a cursor with
// a third word recording the initial byte count. Place zero is reserved.
enum ViewType : U { CursorView = 26, OptionalChar, OptionalSize, PrefixLiteral, OptionConstructor };
enum ViewOp : U {
    ViewBegin = 48,
    Input,
    IndexParam,
    Scalar,
    Project,
    MakeCursor,
    MoveView,
    Length,
    Empty,
    Prefix,
    Search,
    Advance,
    Pick,
    OrElse,
    Absent,
    Present,
    Propagate,
    Difference,
    Negation,
    SkipUnless,
    ShortCircuit,
    Output,
    Ignore
};
constexpr U ViewLimit = 96;
struct Views {
    Resolve q;
    Module &module;
    const Response &response;
    U owner;
    Job &j;
    const Contract &c;
    const Body &body;
    U record = 0, lenField = 0, iterField = 0;
    bool unique = false;
    DEVICE U term(U k) const { return k < c.count ? c.types[k].code & 65535 : 0; }
    DEVICE U type(U i) const { return j.facts[i].type; }
    DEVICE U next(U i) const { return j.t.nodes[i].next; }
    DEVICE U emit(U op, U dst = 0, U a = 0, U b = 0, U target = 0) {
        U index = j.nir++;
        j.ir[index] = {op, dst, a, b, target, index + 1};
        return index;
    }

    // Resolve the record by declaration identity. Hidden cfg fields are
    // absent in release. Reject extra live fields or a changed iterator type.
    DEVICE bool fields(U origin) {
        auto &names = module.names;
        for (U i = 0; i < names.count; i++) {
            U token = names.items[i] + 1;
            if (q.at(token) == origin && q.word(token - 1, "struct"))
                record = token;
        }
        if (!record || q.kind(record + 1) != '<' || q.kind(record + 2) != Lifetime ||
            q.kind(record + 3) != '>' || q.kind(record + 4) != '{')
            return false;
        U end = q.mate(record + 4);
        for (U i = record + 5; i < end;) {
            if (q.a.hidden[i]) {
                ++i;
                continue;
            }
            if (q.kind(i) != Name || q.kind(i + 1) != ':')
                return false;
            if (!lenField && q.word(i + 2, "usize")) {
                lenField = i;
                i += 3;
            } else if (!iterField && q.word(i + 2, "Chars") && q.kind(i + 3) == '<' &&
                       q.equal(i + 4, record + 2) && q.kind(i + 5) == '>') {
                if (module.scope.chars[q.file(i)] != 1)
                    return false;
                iterField = i;
                i += 6;
            } else
                return false;
            if (i < end && q.kind(i++) != ',')
                return false;
        }
        return lenField && iterField;
    }
    DEVICE bool signature() {
        if (c.error || c.bound || !c.arity || c.arity > 2 || !j.t.root || j.t.count > ViewLimit ||
            (term(0) != SharedRef && term(0) != UniqueRef))
            return false;
        unique = term(0) == UniqueRef;
        U p = 1;
        if (term(p) == StringSlice && !unique) {
            j.sig.input = StringSlice;
            ++p;
        } else if (term(p) == RowType && term(p + 1) == ErasedLife && fields(c.types[p].origin)) {
            j.sig.input = CursorView;
            p += 2;
        } else
            return false;
        if (c.arity == 2 && term(p++) != MachineSize)
            return false;
        U t = term(p++);
        if (t == MaybeType) {
            U inner = term(p++);
            t = inner == Char ? OptionalChar : inner == MachineSize ? OptionalSize : 0u;
        } else if (t == RowType && term(p) == ErasedLife && fields(c.types[p - 1].origin)) {
            t = CursorView;
            ++p;
        } else if (t == CharsType && term(p) == ErasedLife)
            ++p;
        else if (t != Bool && t != Char && t != MachineSize)
            return false;
        if (!t || p != c.count)
            return false;
        j.sig.result = t;
        return true;
    }
    DEVICE U path(U i, U token) {
        auto &f = j.facts[i];
        auto &x = j.t.nodes[i];
        if (x.first != token)
            return 0;
        U decl = q.a.resolved[token];
        if (decl) {
            f.def = q.at(decl);
            for (U k = 0; k < c.arity; k++)
                if (c.binding[k] == f.def) {
                    emit(k ? IndexParam : Input, i);
                    return k ? MachineSize : j.sig.input;
                }
            for (U n = 1; n <= j.t.count; n++) {
                auto pat = j.t.nodes[n];
                if (pat.op == PatternExpr && pat.token == decl && type(n)) {
                    emit(MoveView, i, j.facts[n].value);
                    return type(n);
                }
            }
        }
        if (q.word(token, "None") && (j.sig.result == OptionalChar || j.sig.result == OptionalSize)) {
            emit(Absent, i);
            return j.sig.result;
        }
        if (q.word(token, "Some"))
            return OptionConstructor;
        for (U k = 1; k <= q.a.out.bodies; k++) {
            auto &v = q.a.out.body[k];
            if (v.kind == Constant && v.file == body.file && q.equal(v.symbol, token) &&
                v.value == v.symbol + 4 && q.word(v.symbol + 2, "char") && q.kind(v.value + 1) == ';' &&
                front::literal(q, v.value, f.value) == Char) {
                f.def = q.at(v.symbol);
                emit(Scalar, i, f.value);
                return Char;
            }
        }
        return 0;
    }
    DEVICE U method(U i, U token, U a, U b) {
        U t = type(a), arg = type(b);
        if (b && next(b))
            return 0;
        if (t == StringSlice) {
            if (!b && q.word(token, "is_empty")) {
                emit(Empty, i, a);
                return Bool;
            }
            if (!b && q.word(token, "len")) {
                emit(Length, i, a);
                return MachineSize;
            }
            if (!b && q.word(token, "chars")) {
                emit(MoveView, i, a);
                return CharsType;
            }
            if (q.word(token, "starts_with") && arg == PrefixLiteral) {
                emit(Prefix, i, a, j.facts[b].value, j.facts[b].def);
                return Bool;
            }
            if (q.word(token, "find") && arg == Char && j.t.nodes[b].op == Lit && j.facts[b].value < 128) {
                emit(Search, i, a, b);
                return OptionalSize;
            }
        }
        if (t == CharsType) {
            if (!b && q.word(token, "as_str")) {
                emit(MoveView, i, a);
                return StringSlice;
            }
            if (!b && q.word(token, "clone")) {
                emit(MoveView, i, a);
                return CharsType;
            }
            if (q.word(token, "nth") && arg == MachineSize && j.t.nodes[a].op == MethodCall) {
                emit(Pick, i, a, b);
                return OptionalChar;
            }
            if (!b && q.word(token, "next") && unique && j.t.nodes[a].op == Member &&
                j.facts[a].def == q.at(iterField) && j.t.nodes[j.t.nodes[a].child].op == PathExpr) {
                emit(Advance, i, a);
                return OptionalChar;
            }
        }
        if ((t == OptionalChar || t == OptionalSize) && q.word(token, "unwrap_or") &&
            arg == (t == OptionalChar ? U(Char) : MachineSize)) {
            emit(OrElse, i, a, b);
            return arg;
        }
        if (t == CursorView && !b && j.t.nodes[a].op == PathExpr) {
            U hit = 0;
            for (U k = 1; k <= q.a.out.bodies; k++) {
                auto &other = q.a.out.body[k];
                if (other.kind != Method || !q.equal(other.symbol, token))
                    continue;
                auto &sig = response.signatures[k];
                if (sig.count != 5 || sig.arity != 1 || sig.types[1].origin != q.at(record) ||
                    (sig.types[0].code & 65535) != SharedRef || (sig.types[3].code & 65535) != CharsType)
                    continue;
                if (hit || owner == k)
                    return 0;
                hit = k;
            }
            if (hit) {
                j.facts[i].def = q.at(q.a.out.body[hit].symbol);
                emit(Dispatch, i, a, 0, hit);
                return CharsType;
            }
        }
        return 0;
    }

    DEVICE U expression(U i) {
        auto x = j.t.nodes[i];
        auto &f = j.facts[i];
        U a = x.child, b = next(a), k = x.token;
        switch (x.op) {
        case PathExpr:
            return path(i, k);
        case Lit: {
            if (q.kind(k) == String) {
                auto tok = q.a.tokens[k];
                auto bytes = q.src.bytes + tok.at;
                if (tok.len < 3 || tok.len > 6 || bytes[0] != '"' || bytes[tok.len - 1] != '"')
                    return 0;
                f.def = tok.len - 2;
                for (U n = 0; n < f.def; n++) {
                    if (bytes[n + 1] == '\\' || (unsigned char)bytes[n + 1] > 127)
                        return 0;
                    f.value |= U(bytes[n + 1]) << (n * 8);
                }
                return PrefixLiteral;
            }
            U ty = front::literal(q, k, f.value);
            if (ty != Char && ty != Bool && ty != Numeric)
                return 0;
            emit(Scalar, i, f.value);
            return ty == Numeric ? MachineSize : ty;
        }
        case MethodCall:
            return method(i, k, a, b);
        case Member:
            if (type(a) != CursorView || b)
                return 0;
            if (q.equal(k, lenField)) {
                f.def = q.at(lenField);
                emit(Project, i, a, 2);
                return MachineSize;
            }
            if (q.equal(k, iterField)) {
                f.def = q.at(iterField);
                emit(Project, i, a, 0);
                return CharsType;
            }
            return 0;
        case FieldExpr:
            if (b)
                return 0;
            if (q.equal(k, lenField) && type(a) == MachineSize)
                f.def = q.at(lenField);
            else if (q.equal(k, iterField) && type(a) == CharsType)
                f.def = q.at(iterField);
            else
                return 0;
            return type(a);
        case StructExpr: {
            if (!record || !q.equal(k, record) || !b || next(b) || j.t.nodes[a].op != FieldExpr ||
                j.t.nodes[b].op != FieldExpr)
                return 0;
            if (type(a) == MachineSize) {
                U tmp = b;
                b = a;
                a = tmp;
            }
            if (type(a) != CharsType || type(b) != MachineSize)
                return 0;
            emit(MakeCursor, i, j.t.nodes[a].child, j.t.nodes[b].child);
            f.def = q.at(record);
            return CursorView;
        }
        case Unary:
            if (q.kind(k) != '!' || type(a) != Bool)
                return 0;
            emit(Negation, i, a);
            return Bool;
        case Binary:
            if (q.kind(k) == '-' && type(a) == MachineSize && type(b) == MachineSize) {
                emit(Difference, i, a, b);
                return MachineSize;
            }
            if (q.kind(k) == Either && type(a) == Bool && type(b) == Bool) {
                emit(MoveView, i, b);
                j.ir[j.entry[i]].target = j.nir;
                return Bool;
            }
            return 0;
        case CallExpr:
            if (type(a) != OptionConstructor || !b || next(b) || (type(b) != Char && type(b) != MachineSize))
                return 0;
            emit(Present, i, b);
            return type(b) == Char ? OptionalChar : OptionalSize;
        case TryExpr:
            if (type(a) != j.sig.result || (type(a) != OptionalChar && type(a) != OptionalSize))
                return 0;
            emit(Propagate, i, a);
            return type(a) == OptionalChar ? U(Char) : MachineSize;
        case ReturnExpr:
            if (!a || type(a) != j.sig.result)
                return 0;
            emit(Output, 0, a);
            return Never;
        case IfExpr:
            if (type(a) != Bool || !b || next(b) || (type(b) != Unit && type(b) != Never))
                return 0;
            j.ir[j.entry[i]].target = j.nir;
            return Unit;
        case LetExpr:
            if (!b || next(b) || j.t.nodes[a].op != PatternExpr || j.t.nodes[a].first != j.t.nodes[a].last ||
                !type(b))
                return 0;
            j.facts[a] = {type(b), b, q.at(j.t.nodes[a].token)};
            return Unit;
        case MacroExpr:
            if (!q.word(k, "debug_assert") || type(a) != Bool || b)
                return 0;
            j.ir[j.entry[i]].target = j.nir;
            return Unit;
        case BlockExpr: {
            U last = a;
            if (!a)
                return Unit;
            while (next(last))
                last = next(last);
            if (type(last) == Never)
                return Never;
            if (q.kind(j.t.nodes[last].last + 1) == ';')
                return Unit;
            emit(MoveView, i, last);
            return type(last);
        }
        default:
            return 0;
        }
    }

    DEVICE bool run() {
        if (!signature())
            return false;
        emit(ViewBegin);
        // Postorder with explicit continuations. Branch instructions precede
        // their conditional subtrees, so neither dead arm can mutate a cursor.
        U i = j.t.root;
        j.parent[i] = 0;
        while (i) {
            auto x = j.t.nodes[i];
            if (x.op == MacroExpr)
                j.entry[i] = emit(Ignore);
            if (x.child) {
                U first = x.op == LetExpr ? next(x.child) : x.child;
                if (!first)
                    return false;
                j.parent[first] = i;
                i = first;
                continue;
            }
            while (i) {
                U t = expression(i);
                if (!t)
                    return false;
                j.facts[i].type = t;
                U p = j.parent[i];
                if (!next(i)) {
                    i = p;
                    continue;
                }
                auto par = j.t.nodes[p];
                if (par.op == IfExpr)
                    j.entry[p] = emit(SkipUnless, 0, i);
                if (par.op == Binary && q.kind(par.token) == Either)
                    j.entry[p] = emit(ShortCircuit, p, i);
                i = next(i);
                j.parent[i] = p;
                break;
            }
        }
        if (type(j.t.root) != j.sig.result)
            return false;
        emit(Output, 0, j.t.root);
        return true;
    }
};

DEVICE void lowerViews(Resolve q, Module &g, U b, const Response &r) {
    auto &j = g.jobs[b];
    auto &body = q.a.out.body[b];
    if (j.reason || j.nir || (body.kind != Function && body.kind != Method))
        return;
    auto old = j.sig;
    Views pass{q, g, r, b, j, r.signatures[b], body};
    if (!pass.run()) {
        j.sig = old;
        if (j.nir) {
            j.nir = 0;
            for (U i = 0; i <= j.t.count; i++)
                j.facts[i] = {};
        }
    }
}
} // namespace graph
