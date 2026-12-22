#pragma once
#include "code.cuh"

namespace flow {
constexpr U Procedure = 33;
DEVICE U term(const Contract &s, U i) { return i < s.count ? s.types[i].code & 65535 : 0; }
DEVICE bool cursor(const Contract &s, U origin) {
    return !s.error && !s.bound && (term(s, 0) == SharedRef || term(s, 0) == UniqueRef) &&
           term(s, 1) == RowType && s.types[1].origin == origin && term(s, 2) == ErasedLife;
}
// Use the same candidate filters for both the CPU scan and the CUDA index.
struct Overloads {
    Resolve q;
    Module &g;
    U name;
    DEVICE U first() const {
#ifdef CUDA_MODULE_INDEX
        return g.lookup.bodies[Lookup::bucket(q, name)];
#else
        return q.a.out.bodies ? 1 : 0;
#endif
    }
    DEVICE U next(U k) const {
#ifdef CUDA_MODULE_INDEX
        return g.lookup.bodyNext[k];
#else
        return k < q.a.out.bodies ? k + 1 : 0;
#endif
    }
};
#ifdef RAW_ESCAPES
#include "../lexer-escapes/resolve.cuh"
#ifdef RAW_LITERALS
#include "../lexer-literal-results/resolve.cuh"
#ifdef RAW_STRINGS
#include "../lexer-string-callbacks/resolve.cuh"
#endif
#endif
#endif
DEVICE bool candidate(Resolve q, Module &g, Response &r, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies || g.names.count > MaxBodies ||
        g.scope.count > MaxBodies)
        return false;
    auto &j = g.jobs[b];
#ifdef RAW_ESCAPES
#ifdef RAW_STRINGS
    if (stringOwner(q, r, j, b))
        return true;
#endif
#ifdef RAW_LITERALS
    if (literalOwner(q, r, j, b))
        return true;
#endif
    if (q.a.out.body[b].file == 2)
        return escapeOwner(q, r, j, b);
#endif
    if (q.a.out.body[b].file != 0)
        return false;
    auto &s = r.signatures[b];
#ifdef LEXER_TOKENS
    if ((j.reason != Signature && j.reason != Unsupported) || !j.t.root || j.t.count > 500 ||
        s.error || s.bound)
        return false;
#ifdef RAW_ITERATOR
    auto &body = q.a.out.body[b];
    if (body.kind == Closure)
        return body.parent && term(r.signatures[body.parent], 2) == IteratorItem;
    if (body.kind == Function && term(s, 2) == IteratorItem)
        return true;
#endif
    if (q.a.out.body[b].kind == Function)
        return s.count == 3 && s.arity == 1 && term(s, 0) == SharedRef &&
               term(s, 1) == StringSlice && term(s, 2) == RowType;
    return q.a.out.body[b].kind == Method && (s.arity == 1 || s.arity == 2) &&
           term(s, 0) == UniqueRef && cursor(s, s.types[1].origin);
#else
    return q.a.out.body[b].kind == Method && j.reason == Signature && j.t.root &&
           j.t.count <= 160 && s.arity == 1 && term(s, 0) == UniqueRef &&
           cursor(s, s.types[1].origin);
#endif
}

// Overload lookup runs per expression on immutable declarations. No dependence
// on the scheduling order or the success of the other bodies in this grid.
DEVICE void resolve(Resolve q, Module &g, Response &r, U b, U lane, U stride) {
    if (!candidate(q, g, r, b))
        return;
    auto &j = g.jobs[b];
    for (U i = 1 + lane; i <= j.t.count; i += stride) {
        auto x = j.t.nodes[i];
        j.cont[i] = j.entry[i] = j.dest[i] = j.tail[i] = j.order[i] = 0;
        j.facts[i] = {};
        for (U k = x.child; k; k = j.t.nodes[k].next) {
            j.parent[k] = i;
            j.tail[i] = k;
        }
#ifdef RAW_ESCAPES
        if (q.a.out.body[b].file == 2) {
            if (x.op == MethodCall || x.op == CallExpr || x.op == ClosureExpr)
                j.order[i] = escapeTarget(q, g, r, b, j, x);
            continue;
        }
#endif
        bool method = x.op == MethodCall;
        if (!method && x.op != CallExpr)
            continue;
        U name = method ? x.token : j.t.nodes[x.child].token;
#ifdef LEXER_TOKENS
        auto callee = j.t.nodes[x.child];
        U origin = r.signatures[b].types[1].origin;
        bool associated = !method && callee.first != callee.last;
        if (associated || (method && callee.op == CallExpr)) {
            auto path = associated ? callee : j.t.nodes[callee.child];
            if (path.last != path.first + 2 || q.kind(path.first + 1) != Path)
                continue;
            U def = Read{q, g.names, q.a.out.body[b], r.signatures[b], 0}.definition(path.first);
            if (!def)
                continue;
            origin = q.at(def);
        }
#endif
        U hit = 0;
        Overloads candidates{q, g, name};
        for (U k = candidates.first(); k; k = candidates.next(k)) {
            const auto &f = q.a.out.body[k];
#ifdef LEXER_TOKENS
            auto &c = r.signatures[k];
            if (f.kind != (method || associated ? Method : Function) || !q.equal(name, f.symbol))
                continue;
            if (associated) {
                if (c.count < 3 || term(c, 2) != RowType || c.types[2].origin != origin)
                    continue;
            } else if (method ? !cursor(c, origin) : f.file != 0)
                continue;
#else
            if (f.kind != (method ? Method : Function) || !q.equal(name, f.symbol))
                continue;
            if (method ? !cursor(r.signatures[k], r.signatures[b].types[1].origin) : f.file != 0)
                continue;
#endif
            if (hit) {
                hit = 0;
                break;
            }
            hit = k;
        }
        j.order[i] = hit;
    }
}

template <class Work> struct BodyBuilder {
    Resolve q;
    Module &g;
    Response &r;
    U owner;
    Work &j;
    const Contract &s;
    U result = 0;
    bool overflow = false;
    DEVICE Expr node(U i) const { return j.t.nodes[i]; }
    DEVICE U next(U i) const { return node(i).next; }
    DEVICE U type(U i) const { return j.facts[i].type; }
    DEVICE U emit(U op, U d = 0, U a = 0, U b = 0, U target = 0) {
        if (j.nir >= MaxIR
#ifdef MATCH_ARMS
            || j.nir >= instructionLimit
#endif
        ) {
            overflow = true;
            return 0;
        }
        U k = j.nir++;
        j.ir[k] = {op, d, a, b, target, k + 1};
        return k;
    }
    DEVICE void defer(U i, U op = Jump, U arg = 0) { j.cont[i] = emit(op, 0, arg, 0, j.cont[i]); }
    DEVICE void patch(U i) {
        while (j.cont[i]) {
            auto &target = j.ir[j.cont[i]].target;
            j.cont[i] = target;
            target = j.nir;
        }
    }
#ifdef LEXER_TOKENS
#include "../lexer-streams/expressions.cuh"
#else
    DEVICE U width(U t) { return t >= EnumBase || t == OptionalChar ? 2 : 1; }
#endif
    DEVICE void move(U d, U a) {
        if (type(a) != Unit && type(a) != Never)
            emit(CopyValue, d, a, width(type(a)));
    }
    DEVICE bool signature() {
        auto &body = q.a.out.body[owner];
        Views v{q, g, r, owner, g.jobs[owner], s, body};
        if (!v.fields(s.types[1].origin))
            return false;
        U t = term(s, 3);
        if (t == SumType && s.count == 4) {
            for (U k = 0; k < g.scope.count; k++) {
                const auto &shape = g.types[k];
                if (shape.error || q.at(shape.name) != s.types[3].origin)
                    continue;
                for (U h = 0; h < g.names.count; h++) {
                    U t = g.names.items[h];
                    if (q.file(t) == body.file && q.word(t, "use") && q.word(t + 1, "self") &&
                        q.kind(t + 2) == Path && q.equal(t + 3, shape.name) &&
                        q.kind(t + 4) == Path && q.kind(t + 5) == '*' && q.kind(t + 6) == ';')
                        result = EnumBase + shape.name;
                }
            }
        } else if ((s.count == 4 && (t == Unit || t == Bool)) ||
                   (s.count == 6 && t == ResultType && term(s, 4) == Unit && term(s, 5) == Unit))
            result = t;
        return result != 0;
    }
    DEVICE U variant(U i, U field = 0) {
        if (result < EnumBase)
            return 0;
        const auto *shape = get(g, result - EnumBase);
        if (!shape || shape->error)
            return 0;
        for (U k = 0; k < shape->variants; k++) {
            auto v = shape->arm[k];
            if (!q.equal(node(i).token, v.name) || v.end - v.begin != U(bool(field)))
                continue;
            if (field) {
                auto f = shape->field[v.begin];
                if (f.type != Bool || type(field) != Bool || !q.equal(f.name, node(field).token))
                    return 0;
                j.facts[field].def = q.at(f.name);
            }
            j.facts[i].def = q.at(v.name);
            emit(Pack, i, k, field);
            return result;
        }
        return 0;
    }
    DEVICE bool constant(U token, U &value) {
        for (U k = 1; k <= q.a.out.bodies; k++) {
            auto &f = q.a.out.body[k];
            if (f.kind == Constant && f.file == 1 && q.equal(token, f.symbol) &&
                q.kind(f.value + 1) == ';' && term(r.signatures[k], 0) == Char &&
                front::literal(q, f.value, value) == Char) {
                for (U h = 0; h < g.names.count; h++) {
                    U t = g.names.items[h];
                    if (q.word(t + 3, "cursor") &&
                        Read{q, g.names, q.a.out.body[owner], r.signatures[owner], 0}.exported(
                            t, token))
                        return true;
                }
            }
        }
        return false;
    }
    // A pattern installed by while-let is visible only in its body.
    DEVICE U binding(U i) {
        U name = node(i).token;
        for (U k = i; j.parent[k]; k = j.parent[k]) {
            U p = j.parent[k];
            auto x = node(p);
            if (x.op != BlockExpr && x.op != WhileExpr)
                continue;
            U hit = 0;
            for (U h = x.child; h && h != k; h = next(h)) {
                if (node(h).op != LetExpr)
                    continue;
                U pat = node(h).child;
                U t = node(pat).token + (x.op == WhileExpr ? 2 : 1);
                if (q.equal(t, name))
                    hit = pat;
            }
            if (hit)
                return hit;
        }
        return 0;
    }
    DEVICE U path(U i) {
        auto x = node(i);
        if (x.first != x.last)
            return 0;
        U p = j.parent[i];
        if (node(p).op == MethodCall && node(p).child == i && q.word(x.token, "self")) {
            j.facts[i].def = s.binding[0];
            return CursorView;
        }
        if (node(p).op == CallExpr && node(p).child == i) {
            if (binding(i))
                return 0;
            return Procedure;
        }
        U local = binding(i);
        if (!local)
            return variant(i);
        j.facts[i].def = j.facts[local].def;
        j.dest[i] = local;
        move(i, local);
        return type(local);
    }
    DEVICE U call(U i) {
        auto x = node(i);
        U a = x.child, b = next(a), k = j.order[i];
        if (next(b))
            return 0;
        if (!k) {
            U t = node(a).token;
            if (x.op != CallExpr || type(a) != Procedure || type(b) != Unit ||
                (!q.word(t, "Ok") && !q.word(t, "Err")))
                return 0;
            emit(ConstantValue, i, q.word(t, "Err"));
            return ResultType;
        }
        const Contract &c = r.signatures[k];
        if (c.error || c.bound || k == owner)
            return 0;
        U t = 0;
        if (x.op == MethodCall) {
            if (type(a) != CursorView || c.arity != 1 + U(bool(b)) ||
                (b && (type(b) != MachineSize || term(c, 3) != MachineSize)))
                return 0;
            U idx = 3 + U(bool(b));
            t = term(c, idx++);
            if (t == MaybeType && term(c, idx++) == Char)
                t = OptionalChar;
            if (idx != c.count ||
                (t != Bool && t != Char && t != OptionalChar && t != MachineSize && t != Unit))
                return 0;
        } else {
            if (type(a) != Procedure || type(b) != Char || c.arity != 1 || c.count != 2 ||
                term(c, 0) != Char || term(c, 1) != Bool)
                return 0;
            t = Bool;
        }
        j.facts[x.op == MethodCall ? i : a].def = q.at(q.a.out.body[k].symbol);
        emit(Dispatch, i, b, x.op == CallExpr, k);
        return t;
    }
    DEVICE U pattern(U i) {
        U arm = j.parent[i], parent = j.parent[arm], test = node(parent).child;
        auto x = node(i);
        if (type(test) != Char)
            return 0;
        if (x.op == Wildcard)
            return i == node(arm).child && q.kind(x.last + 1) == MatchArrow ? Char : Unknown;
        if (!next(arm))
            return 0;
        U start = j.entry[arm];
        for (U t = x.first; t <= x.last;) {
            U lo = 0, hi = 0;
            if (front::literal(q, t, lo) != Char && !constant(t, lo))
                return 0;
            hi = lo;
            if (++t <= x.last && q.word(t, "..=")) {
                if (++t > x.last || front::literal(q, t++, hi) != Char || hi < lo)
                    return 0;
            }
            emit(Within, test, lo, hi);
            if (t <= x.last && (q.kind(t++) != '|' || t > x.last))
                return 0;
        }
        if (q.kind(x.last + 1) == '|')
            return Char;
        defer(arm);
        for (U k = start; k + 1 < j.nir; k++)
            j.ir[k].target = j.nir;
        return Char;
    }
    DEVICE U literal(U i) {
        auto &f = j.facts[i];
        U t = node(i).token;
        U ty = front::literal(q, t, f.value);
        if (ty == Numeric)
            ty = MachineSize;
        if (!ty && q.kind(t) == Number) {
            auto tok = q.a.tokens[t];
            auto str = q.src.bytes + tok.at;
            if (tok.len <= 5)
                return 0;
            U len = tok.len - 5;
            for (U k = 0; k < 5; k++)
                if (str[len + k] != "usize"[k])
                    return 0;
            if (!number(str, len, 10, f.value))
                return 0;
            ty = MachineSize;
        }
        emit(ConstantValue, i, f.value);
        return ty;
    }
    DEVICE U init(U i, U a, U b) {
        auto pat = node(a);
        if (pat.op != PatternExpr || next(b) || !b)
            return 0;
        if (node(j.parent[i]).op == WhileExpr) {
            if (type(b) != OptionalChar || !q.word(pat.token, "Some") ||
                pat.last != pat.token + 3 || q.kind(pat.token + 1) != '(' ||
                q.kind(pat.token + 2) != Name || q.kind(pat.last) != ')')
                return 0;
            j.facts[a] = {Char, 0, q.at(pat.token + 2)};
            emit(CopyValue, i, b, 1);
            // The payload is visible only after a successful test.
            return Bool;
        }
        if (!q.word(pat.token, "mut") || pat.last != pat.token + 1 || q.kind(pat.last) != Name ||
            (type(b) != MachineSize && type(b) != Bool))
            return 0;
        j.facts[a] = {type(b), 0, q.at(pat.last)};
        move(a, b);
        return Unit;
    }

    DEVICE U end(U i) {
        auto x = node(i);
        U p = j.parent[i], a = x.child, b = next(a), c = next(b), t = x.token, last = j.tail[i];
#ifdef LEXER_TOKENS
        U lowered = tokenEnd(i);
        if (lowered != ~0u)
            return lowered;
#endif
        if (node(p).op == ArmExpr && next(i) && !q.word(t, "if"))
            return pattern(i);
        switch (x.op) {
        case Lit:
            return literal(i);
        case PathExpr:
            return path(i);
        case MethodCall:
        case CallExpr:
            return call(i);
        case PatternExpr:
            if (node(p).op == LetExpr)
                return Unit;
            if (node(p).op != ArmExpr || !q.word(t, "if") || !next(p) || type(a) != Bool || b)
                return 0;
            defer(p, IfZero, a);
            return Bool;
        case LetExpr:
            return init(i, a, b);
        case AssignExpr: {
            U slot = j.dest[a];
            if (!slot || node(a).op != PathExpr || !q.word(node(slot).token, "mut") || !b || c)
                return 0;
            if (type(a) != type(b)) {
                j.reason = TypeMismatch;
                j.at = q.at(node(b).first);
                return 0;
            }
            if (q.kind(t) == '=')
                move(slot, b);
            else if (type(a) == MachineSize && (q.word(t, "+=") || q.word(t, "-=")))
                emit(q.word(t, "+=") ? Add : Sub, slot, slot, b);
            else
                return 0;
            return Unit;
        }
        case Unary:
            if (q.kind(t) != '!' || type(a) != Bool || b)
                return 0;
            emit(Invert, i, a);
            return Bool;
        case Binary:
            if (c || !b || type(a) != type(b))
                return 0;
            if (q.kind(t) == Both || q.kind(t) == Either) {
                if (type(a) != Bool)
                    return 0;
                move(i, b);
                patch(i);
                return Bool;
            }
            if (q.kind(t) != Equality ||
                (type(a) != Bool && type(a) != Char && type(a) != MachineSize))
                return 0;
            emit(q.word(t, "==") ? Eq : Ne, i, a, b);
            return Bool;
        case TupleExpr:
            return a ? Unknown : Unit;
        case FieldExpr:
            if (!a || b || node(p).op != StructExpr || q.kind(t + 1) != ':')
                return 0;
            move(i, a);
            return type(a);
        case StructExpr:
            return a && !b && node(a).op == FieldExpr ? variant(i, a) : 0;
        case BlockExpr:
            if (!last)
                return Unit;
            if (type(last) == Never)
                return Never;
            if (q.kind(node(last).last + 1) == ';')
                return Unit;
            move(i, last);
            return type(last);
        case MacroExpr:
            if (!q.word(t, "debug_assert") || type(a) != Bool || b)
                return 0;
            // Checked, then erased for release.
            j.nir = j.entry[i];
            return Unit;
        case ReturnExpr:
            if (b || (a ? type(a) : U(Unit)) != result)
                return 0;
            emit(Complete, 0, result == Unit ? 0 : a, width(result));
            return Never;
        case BreakExpr: {
            if (a)
                return 0;
            while (p && node(p).op != LoopExpr && node(p).op != WhileExpr)
                p = j.parent[p];
            if (!p)
                return 0;
            defer(p);
            return Never;
        }
        case LoopExpr:
        case WhileExpr: {
            bool cond = x.op == WhileExpr;
            if (!a || cond != bool(b) || c || (type(last) != Unit && type(last) != Never))
                return 0;
            bool diverges = !j.cont[i];
            emit(Jump, 0, 0, 0, j.entry[i]);
            patch(i);
            return diverges ? Never : Unit;
        }
        case ArmExpr:
            if (!b || (type(last) != Never && type(last) != Unit))
                return 0;
            if (next(i))
                defer(p);
            patch(i);
            return Unit;
        case MatchExpr:
            if (!b || type(a) != Char || node(node(last).child).op != Wildcard)
                return 0;
            patch(i);
            return Unit;
        case IfExpr:
            if (!b || next(c) || type(a) != Bool)
                return 0;
            if (!c && type(b) != Unit && type(b) != Never)
                return 0;
            if (c && type(b) != type(c))
                return 0;
            if (c)
                move(i, c);
            patch(i);
            return c ? type(c) : U(Unit);
        }
        return 0;
    }
    // Run before evaluating a sibling, including before a guard or a
    // short-circuited operand. Fixups are linked through branch targets.
    DEVICE bool between(U p, U i) {
        auto x = node(p);
        if (x.op == IfExpr || x.op == WhileExpr) {
            if (i == x.child) {
                if (type(i) != Bool)
                    return false;
                defer(p, IfZero, i);
                if (x.op == WhileExpr && node(i).op == LetExpr) {
                    U pat = node(i).child;
                    emit(UnwrapChar, pat, next(pat));
                }
            } else {
                move(p, i);
                U skip = emit(Jump);
                patch(p);
                j.cont[p] = skip;
            }
        }
        if (x.op == Binary && (q.kind(x.token) == Both || q.kind(x.token) == Either)) {
            move(p, i);
            defer(p, q.kind(x.token) == Both ? U(IfZero) : U(BranchTrue), i);
        }
        return true;
    }
#ifdef MATCH_ARMS
    U instructionLimit = MaxIR;
#endif
    DEVICE bool beginBody() {
#ifdef LEXER_TOKENS
        if (!tokenSignature())
#else
        if (!signature())
#endif
            return false;
        j.reason = Unsupported;
        j.nir = 0;
        emit(BeginFlow);
        j.parent[j.t.root] = 0;
        return true;
    }
    // A sub-walk may stop before entering a sibling or after completing
    // its own subtree. A joined match resumes by visiting its exit.
    DEVICE bool walk(U i, U before = 0, U after = 0, bool exiting = false) {
        while (i) {
            if (!exiting) {
                if (i == before)
                    return true;
                j.entry[i] = j.nir;
                if (node(i).child) {
                    i = node(i).child;
                    continue;
                }
            }
            exiting = false;
            while (i) {
                U t = end(i);
                if (!t || overflow) {
                    if (overflow)
                        j.reason = Capacity;
                    if (j.reason != TypeMismatch)
                        j.at = q.at(node(i).token);
                    return false;
                }
                j.facts[i].type = t;
                if (i == after)
                    return true;
                U p = j.parent[i];
                if (!next(i)) {
                    i = p;
                    continue;
                }
                if (!between(p, i))
                    return false;
                i = next(i);
                break;
            }
        }
        return !before && !after;
    }
    DEVICE bool finishBody() {
        U root = j.t.root;
        if (type(root) != result && type(root) != Never)
            return false;
        emit(Complete, 0, result == Unit || type(root) == Never ? 0 : root,
             type(root) == Never ? 1 : width(result));
        if (overflow)
            return false;
        j.sig = {0, CursorView, result, 0};
#ifdef RAW_ITERATOR
#ifdef RAW_ESCAPES
        if (result == ScanResult)
            j.sig.input = CharInput;
        if (result == ErrorTag)
            j.sig.input = U32;
#ifdef RAW_LITERALS
        if (result == U8)
            j.sig.input = Char;
        if (result == PositionError)
            j.sig.input = OffsetMapper;
#endif
#endif
        if (result == MaybeRecord)
            j.sig.input = Environment;
        else if (term(s, 1) == StringSlice)
            j.sig.input = StringSlice;
#ifdef RAW_STRINGS
        if (role != None)
            j.sig.input = role == Skip ? U(BorrowChars) : role == Adapter ? U(CallbackAdapter) : U(Callback);
#endif
#endif
        return true;
    }
    DEVICE bool run() { return beginBody() && walk(j.t.root) && finishBody(); }
};

using Builder = BodyBuilder<Job>;
DEVICE void lower(Resolve q, Module &g, Response &r, U b) {
    if (!candidate(q, g, r, b))
        return;
    Job &j = g.jobs[b];
    if (!Builder{q, g, r, b, j, r.signatures[b]}.run()) {
        j.nir = 0;
        for (U i = 1; i <= j.t.count; i++)
            j.facts[i] = {};
        return;
    }
    j.reason = j.at = 0;
    FlowCode{j, nullptr, 0, 0}.run();
}
#ifdef __CUDACC__
#ifdef CUDA_MODULE_INDEX
#include "../lexer-module-index/index.cuh"
#endif
#ifdef PARALLEL_BINDINGS
#include "../lexer-local-bindings/bindings.cuh"
#endif
__global__ void resolveCalls(const Source *s, Arena *a, Module *g, Response *r) {
    Resolve q{{{*s, *a}}};
    U b = blockIdx.x + 1;
    resolve(q, *g, *r, b, threadIdx.x, blockDim.x);
#ifdef STREAM_WARP
    if (!candidate(q, *g, *r, b))
        return;
    Job &j = g->jobs[b];
    Builder builder{q, *g, *r, b, j, r->signatures[b]};
    for (U i = 1 + threadIdx.x; i <= j.t.count; i += blockDim.x) {
        auto x = j.t.nodes[i];
        if (x.op == PathExpr || x.op == StructExpr)
            j.order[i] = builder.selectVariant(i);
    }
#endif
}
#ifdef SHARED_BODIES
#include "../lexer-shared-bodies/lower.cuh"
#elif defined(WARP_DEPENDENCIES)
__global__ void bodiesWithEdges(const Source *s, Arena *a, Module *g, Response *r) {
#else
__global__ void bodies(const Source *s, Arena *a, Module *g, Response *r) {
#endif
#ifndef SHARED_BODIES
#ifdef STREAM_WARP
    U b = blockIdx.x + 1;
    Resolve q{{{*s, *a}}};
    if (b > a->out.bodies)
        return;
    if (!threadIdx.x)
        lower(q, *g, *r, b);
    __syncwarp();
    auto &j = g->jobs[b];
#ifdef WARP_DEPENDENCIES
    if (a->out.error != ~Wide(0) || j.reason)
        return;
    collectEdges(*g, b, a->out.bodies);
    __syncwarp();
#endif
    if (!j.reason && j.nir && j.ir[0].op == BeginFlow)
        FlowCode{j, nullptr, 0, 0}.layoutWarp();
#else
    lower(Resolve{{{*s, *a}}}, *g, *r, blockIdx.x + 1);
#endif
}
#endif
__global__ void artifact(const Source *s, Arena *a, Module *g, Reply *r) {
    publish<FlowCode>(Resolve{{{*s, *a}}}, *g, *r, blockIdx.x + 1, threadIdx.x, blockDim.x);
#ifdef STREAM_WARP
    U b = blockIdx.x + 1;
    if (r->error || a->out.error != ~Wide(0) || b > a->out.bodies || r->summary[b].reason)
        return;
    auto &j = g->jobs[b];
    if (j.nir && j.ir[0].op == BeginFlow)
        FlowCode{j, r, 0, r->summary[b].word}.emitWarp();
#endif
}
#endif
} // namespace flow
