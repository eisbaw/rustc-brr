#pragma once
#include "parse.cuh"

namespace front {
DEVICE U scalar(Resolve q, U i) {
    return q.word(i, "bool")   ? Bool
           : q.word(i, "char") ? Char
           : q.word(i, "u8")   ? U8
           : q.word(i, "u32")  ? U32
                               : Unknown;
}
// Compact module declarations once. The insertion order of enum names
// has no meaning: resolve exactly one declaration by file and spelling.
DEVICE void indexName(Resolve q, U i, Scope &scope) {
    if (i > q.n() || q.parent(i) || q.a.hidden[i] || q.kind(i) != Name)
        return;
    if (q.word(i, "enum") && q.kind(i + 1) == Name) {
#ifdef __CUDACC__
        U slot = atomicAdd(&scope.count, 1u);
#else
        U slot = scope.count++;
#endif
        if (slot < MaxBodies)
            scope.enums[slot] = i + 1;
    }
    if (q.word(i, "use") && q.word(i + 1, "std") && q.kind(i + 2) == Path && q.word(i + 3, "str") &&
        q.kind(i + 4) == Path && q.word(i + 5, "Chars") && q.kind(i + 6) == ';') {
#ifdef __CUDACC__
        atomicAdd(&scope.chars[q.file(i)], 1u);
#else
        ++scope.chars[q.file(i)];
#endif
    }
}
// Fieldless enums use source discriminant order within the private scalar ABI.
DEVICE U enumType(Resolve q, const Scope &scope, U name, U &count) {
    if (scope.count > MaxBodies)
        return Unknown;
    U found = 0;
    for (U k = 0; k < scope.count; ++k) {
        U i = scope.enums[k];
        if (q.file(i) != q.file(name) || !q.equal(i, name))
            continue;
        if (found)
            return Unknown;
        found = i;
    }
    if (found)
        count = fieldlessVariants(q, found);
    return count ? EnumBase + found : U(Unknown);
}
DEVICE void signature(Resolve q, const Scope &scope, U id, Job &j) {
    auto f = q.a.out.body[id];
    auto &s = j.sig;
    if (f.kind == Generated && j.t.root) {
        s.param = f.symbol;
        s.input = s.result = enumType(q, scope, f.receiver, s.variants);
        return;
    }
    if (f.kind == Constant) {
        if (f.value == f.symbol + 4 && q.kind(f.symbol + 1) == ':')
            s.result = scalar(q, f.symbol + 2);
        return;
    }
    if (f.kind != Function && f.kind != Method)
        return;
    U end = q.mate(f.params);
    if (f.params != f.symbol + 1 || q.kind(end + 1) != Arrow || f.value != end + 3)
        return;
    s.result = scalar(q, end + 2);
    if (!s.result)
        return;
    if (end == f.params + 1)
        return;
    U p = s.param = f.params + 1;
    if (f.kind == Method && end == p + 1 && q.word(p, "self") && q.word(f.receiver - 2, "impl"))
        s.input = enumType(q, scope, f.receiver - 1, s.variants);
    else if (end == p + 3 && q.kind(p) == Name && q.kind(p + 1) == ':')
        s.input = scalar(q, p + 2);
    if (!s.input)
        s.result = 0;
}

DEVICE bool number(const char *s, U n, U radix, U &value) {
    value = 0;
    bool seen = false;
    for (U i = 0; i < n; ++i) {
        char c = s[i];
        if (c == '_')
            continue;
        U d = digit(c)               ? c - '0'
              : c >= 'a' && c <= 'f' ? c - 'a' + 10
              : c >= 'A' && c <= 'F' ? c - 'A' + 10
                                     : 16;
        if (d >= radix || value > (~0u - d) / radix)
            return false;
        value = radix * value + d;
        seen = true;
    }
    return seen;
}
DEVICE U literal(Resolve q, U i, U &v) {
    auto t = q.a.tokens[i];
    auto s = q.src.bytes + t.at;
    U n = t.len;
    if (q.word(i, "true") || q.word(i, "false")) {
        v = q.word(i, "true");
        return Bool;
    }
    if (t.kind == Number) {
        bool hex = n > 2 && s[0] == '0' && s[1] == 'x';
        if (number(s + 2 * hex, n - 2 * hex, hex ? 16 : 10, v))
            return Numeric;
    }
    if (t.kind != Literal)
        return Unknown;
    bool byte = s[0] == 'b';
    s += byte;
    n -= byte;
    if (n < 3 || s[0] != '\'' || s[n - 1] != '\'')
        return Unknown;
    if (n == 3 && (unsigned char)s[1] < 128)
        v = s[1];
    else if (s[1] != '\\')
        return Unknown;
    else if (n == 4) {
        switch (s[2]) {
        case '0':
            v = 0;
            break;
        case 'n':
            v = 10;
            break;
        case 'r':
            v = 13;
            break;
        case 't':
            v = 9;
            break;
        case '\'':
        case '"':
        case '\\':
            v = s[2];
            break;
        default:
            return Unknown;
        }
    } else if (n == 6 && s[2] == 'x') {
        if (!number(s + 3, 2, 16, v) || (!byte && v > 127))
            return Unknown;
    } else if (!byte && n >= 7 && s[2] == 'u' && s[3] == '{' && s[n - 2] == '}') {
        if (!number(s + 4, n - 6, 16, v) || v > 0x10ffff || (v >= 0xd800 && v <= 0xdfff))
            return Unknown;
    } else
        return Unknown;
    return byte ? U8 : Char;
}
struct Checker {
    Resolve q;
    Workspace &w;
    Job &j;
    Tree &t;
    DEVICE void fail(U token, U why = TypeMismatch) {
        if (!j.reason) {
            j.reason = why;
            j.at = q.at(token);
        }
    }
    DEVICE U next(U i) const { return t.nodes[i].next; }
    DEVICE U ty(U i) const { return j.facts[i].type; }
    DEVICE void expect(U i, U expected) {
        if (ty(i) == Numeric && (expected == U8 || expected == U32)) {
            if (expected == U8 && j.facts[i].value > 255)
                return fail(t.nodes[i].token);
            j.facts[i].type = expected;
        }
        if (!expected || (ty(i) != expected && ty(i) != Never))
            fail(t.nodes[i].token);
    }
    DEVICE U common(U i, U k) {
        if (ty(i) == Numeric)
            expect(i, ty(k));
        if (ty(i) == Never)
            return ty(k);
        expect(k, ty(i));
        return ty(i);
    }
    DEVICE U path(U i) {
        auto x = t.nodes[i];
        auto &r = j.facts[i];
        U token = x.token;
        if (token == j.sig.param && q.word(token, "Clone")) {
            r.def = token;
            return j.sig.input;
        }
        U p = j.parent[i];
        if (t.nodes[p].op == Cast && i == j.tail[p] && x.first == token)
            return scalar(q, token);
        // Only the pinned UnicodeXID trait is imported. Its implementation
        // is selected after the receiver has a concrete scalar type.
        if (t.nodes[p].op == CallExpr && t.nodes[p].child == i && token == x.first + 4 &&
            q.word(token - 4, "unicode_xid") && q.word(token - 2, "UnicodeXID") &&
            q.kind(token - 3) == Path && q.kind(token - 1) == Path) {
            if (q.word(token, "is_xid_start"))
                r.value = XidStart;
            if (q.word(token, "is_xid_continue"))
                r.value = XidContinue;
            return r.value ? Bool : Unknown;
        }
        if (t.nodes[p].op == CallExpr && t.nodes[p].child == i && x.first == token && !q.a.resolved[token]) {
            for (U b = 1; b <= q.a.out.bodies; ++b) {
                auto &f = q.a.out.body[b];
                if (f.kind == Function && !f.parent && f.file == q.file(token) && q.equal(f.symbol, token) &&
                    w.jobs[b].sig.result) {
                    if (r.def)
                        return Unknown;
                    r.def = b;
                }
            }
            return r.def ? w.jobs[r.def].sig.result : U(Unknown);
        }
        // A local binding index can never stand in for an import or callee.
        if (t.nodes[p].op == CallExpr && t.nodes[p].child == i)
            return Unknown;
        auto s = j.sig;
        if (s.input >= EnumBase && x.first + 2 == token && q.kind(token - 1) == Path &&
            q.equal(x.first, s.input - EnumBase)) {
            for (U n = 0; n < s.variants; ++n) {
                U name = s.input - EnumBase + 2 + n * 2;
                if (q.equal(token, name)) {
                    r.value = n;
                    r.def = name;
                    return s.input;
                }
            }
        }
        r.def = q.a.resolved[token];
        if (!r.def || q.kind(token - 1) == Path)
            return Unknown;
        if (r.def == s.param)
            return s.input;
        for (U k = 1; k <= t.count; ++k)
            if (t.nodes[k].op == PatternExpr && t.nodes[k].token == r.def) {
                r.value = k;
                return ty(k);
            }
        return Unknown;
    }
    DEVICE U infer(U i) {
        auto x = t.nodes[i];
        U k = x.token, a = x.child, b = next(a), c = next(b), last = j.tail[i];
        auto &r = j.facts[i];
        switch (x.op) {
        case Lit:
            return literal(q, k, r.value);
        case PathExpr:
            return path(i);
        case Wildcard:
            return Unit;
        case PatternExpr:
            if (x.first == x.last && t.nodes[j.parent[i]].op == LetExpr)
                return Unit;
            break;
        case LetExpr:
            if (!b || c || t.nodes[a].op != PatternExpr || ty(b) == Numeric)
                break;
            j.facts[a].type = ty(b);
            return Unit;
        case BlockExpr:
            for (U child = a; child; child = next(child)) {
                if (child != last && ty(child) != Unit && ty(child) != Never)
                    return Unknown;
            }
            if (!a)
                return Unit;
            if (q.kind(t.nodes[last].last + 1) == ';' && ty(last) != Never)
                return Unit;
            return ty(last);
        case ReturnExpr:
            if (!a || b)
                break;
            expect(a, j.sig.result);
            return Never;
        case Unary:
            if (a && !b && k == j.sig.param && q.word(k, "Clone") && ty(a) >= EnumBase)
                return ty(a);
            if (!a || b || q.kind(k) != '!' || ty(a) != Bool)
                break;
            return Bool;
        case Cast:
            if (!b || c || !(ty(a) == Char || ty(a) == U32 || ty(a) == U8 || ty(a) == Bool))
                break;
            if (ty(b) == U32 || (ty(b) == U8 && ty(a) != Char))
                return ty(b);
            break;
        case Binary: {
            if (!b || c)
                break;
            U type = common(a, b);
            if (q.kind(k) == Both || q.kind(k) == Either)
                return type == Bool ? Bool : Unknown;
            if (type != U32 && type != U8 && type != Char && type != Bool)
                break;
            if (q.word(k, "=="))
                r.value = Eq;
            else if (q.word(k, "!="))
                r.value = Ne;
            else if (q.word(k, "<"))
                r.value = Lt;
            else if (q.word(k, "<="))
                r.value = Le;
            else if (q.word(k, ">"))
                r.value = Gt;
            else if (q.word(k, ">="))
                r.value = Ge;
            else if (type == U32) {
                if (q.word(k, "+"))
                    r.value = Add;
                if (q.word(k, "-"))
                    r.value = Sub;
                if (q.word(k, "*"))
                    r.value = Mul;
            }
            if (r.value)
                return r.value <= Ge ? U(Bool) : type;
            break;
        }
        case IfExpr:
            if (!b || next(c))
                break;
            expect(a, Bool);
            if (c)
                return common(b, c);
            expect(b, Unit);
            return Unit;
        case ArmExpr:
            if (!b)
                break;
            for (U n = a; n != last; n = next(n))
                if (t.nodes[n].op != Lit && t.nodes[n].op != Wildcard && t.nodes[n].op != PathExpr)
                    return Unknown;
            if (!q.word(t.nodes[last].first - 1, "=>"))
                break;
            return ty(last);
        case MatchExpr: {
            U mask = 0;
            bool any = false;
            if (!b)
                break;
            for (U arm = b; arm; arm = next(arm)) {
                if (t.nodes[arm].op != ArmExpr)
                    return Unknown;
                for (U n = t.nodes[arm].child; n != j.tail[arm]; n = next(n)) {
                    if (t.nodes[n].op == Wildcard) {
                        any = true;
                        continue;
                    }
                    expect(n, ty(a));
                    if (t.nodes[n].op == PathExpr && ty(n) < EnumBase)
                        return Unknown;
                    if (ty(n) >= EnumBase)
                        mask |= 1u << j.facts[n].value;
                }
                if (arm != b)
                    expect(arm, ty(b));
            }
            if (!any && !(ty(a) >= EnumBase && mask == (1ull << j.sig.variants) - 1))
                fail(k, Incomplete);
            return ty(b);
        }
        case MethodCall: {
            if (!a || b || ty(a) < EnumBase)
                break;
            for (U m = 1; m <= q.a.out.bodies; ++m) {
                auto &f = q.a.out.body[m];
                if (f.kind == Method && q.equal(f.symbol, k) && w.jobs[m].sig.input == ty(a)) {
                    if (r.def)
                        return Unknown;
                    r.def = m;
                }
            }
            if (r.def)
                return w.jobs[r.def].sig.result;
            break;
        }
        case CallExpr: {
            if (!a || t.nodes[a].op != PathExpr || c)
                break;
            if (j.facts[a].value) {
                if (j.facts[a].def || j.facts[a].value > XidContinue)
                    return Unknown;
                if (!b || ty(b) != Char)
                    return Unknown;
                r.value = j.facts[a].value;
                j.facts[a].def = Char;
                return Bool;
            }
            U target = j.facts[a].def;
            if (!target || target > q.a.out.bodies)
                break;
            auto s = w.jobs[target].sig;
            if (bool(b) != bool(s.input))
                break;
            if (b)
                expect(b, s.input);
            r.def = target;
            return s.result;
        }
        default:
            break;
        }
        return Unknown;
    }
    DEVICE void check() {
        if (!j.sig.result)
            return fail(q.a.out.body[&j - w.jobs].symbol, Signature);
        // Reverse a right-to-left traversal. Initializers precede references in
        // the resulting postorder even when the parser allocated wrappers last.
        U top = 0, n = 0;
        j.pc[top++] = t.root;
        while (top) {
            U i = j.pc[--top];
            if (!i || i > t.count || n >= t.count)
                return fail(0, Syntax);
            j.order[++n] = i;
            j.tail[i] = 0;
            for (U k = t.nodes[i].child; k; k = next(k)) {
                if (k > t.count || n + top >= t.count)
                    return fail(0, Syntax);
                j.pc[top++] = k;
                j.parent[k] = i;
                j.tail[i] = k;
            }
        }
        if (n != t.count)
            return fail(0, Syntax);
        j.parent[t.root] = 0;
        for (U p = n; p && !j.reason; --p) {
            U i = j.order[p];
            auto &f = j.facts[i];
            f.type = infer(i);
            if (!f.type)
                fail(t.nodes[i].token, t.nodes[i].op == PathExpr ? Unbound : Unsupported);
        }
        if (!j.reason)
            expect(t.root, j.sig.result);
        for (U i = 1; i <= n; ++i)
            if (ty(i) == Numeric)
                fail(t.nodes[i].token, Incomplete);
    }
};
} // namespace front
