#pragma once
#include <stdint.h>

// Both schedules run these same passes. The host checks QIN2 framing and
// index bounds only. Dense HIR ids, never names, identify all local uses.
#define HD __host__ __device__
using U = uint32_t;
struct Node {
    U owner, local, parent, lo, hi, ctxt, kind, op, name, aux;
    U target, crate, index, first_trait, traits, span_parent;
};
struct Body {
    U def, parent, root, decl, value, params, kind;
};
struct Syntax {
    U offset, count, tag, low, high;
};
struct Import {
    U trait_crate, method, receiver, result, impl_crate, definition, symbol;
};
struct HostType {
    U before, after, scalar, adjustments, crate, method, path, args, field, root, record, reference;
};
#ifdef TYPED_HIR
constexpr bool Typed = true;
#else
constexpr bool Typed = false;
#endif
struct Image {
    const U *p, *types;
    HD U count() const { return p[4]; }
    HD const Node &node(U i) const { return reinterpret_cast<const Node *>(p + 11 + 5 * p[1] + 5 * p[2])[i]; }
    HD const Body &body(U i) const { return reinterpret_cast<const Body *>(&node(0) + p[3])[i]; }
    HD const U *arguments() const { return reinterpret_cast<const U *>(&body(0) + count()); }
    HD const Syntax &syntax(U i) const {
        auto after = arguments();
        return reinterpret_cast<const Syntax *>(after + 3 * p[5] + 3 * p[6] + 4 * p[8])[i];
    }
    HD const U *edges(U i) const { return reinterpret_cast<const U *>(&syntax(0) + p[3]) + syntax(i).offset; }
    HD const Import *imports() const {
        return reinterpret_cast<const Import *>(reinterpret_cast<const U *>(&syntax(0) + p[3]) + p[9]);
    }
    HD const HostType *typed() const { return reinterpret_cast<const HostType *>(imports() + p[10]); }
    HD const char *text(U offset) const {
        return reinterpret_cast<const char *>(typed() + (Typed ? p[3] : 0)) + offset;
    }
    HD bool eq(U offset, const char *s) const {
        const char *a = text(offset);
        while (*a && *a == *s) {
            ++a;
            ++s;
        }
        return *a == *s;
    }
    HD bool op(U i, const char *s) const { return eq(node(i).op, s); }
    HD U owner(U def) const {
        auto owners = p + 11 + 5 * p[1];
        for (U j = 0; j < p[2]; ++j)
            if (owners[j * 5] == def)
                return owners[j * 5 + 2];
        return 0;
    }
    HD U find(U def) const {
        for (U j = 0; j < count(); ++j)
            if (body(j).def == def)
                return j;
        return count();
    }
};

enum Type : U { Unknown, Bool, Char, U32, U64, Unsuffixed, Param, Unique, Closure, Unit, EnumBase };
#include "infer.cuh"

enum Op : U {
    None,
    Arg,
    Lit,
    Read,
    Add,
    Sub,
    Mul,
    Xor,
    Or,
    And,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    Borrow,
    Load,
    Store,
    JumpFalse,
    Jump,
    Join,
    Drop,
    Invoke,
    FieldLoad,
    FieldStore,
    Return
};
enum Error : U {
    Ok,
    UnsupportedOwner,
    Signature,
    Type,
    Pattern,
    Expression,
    Mismatch,
    Call,
    Capacity,
    Overlap,
    BorrowedRead,
    Immutable,
    Family,
    Move,
    Lifetime,
    Malformed,
    Duplicate,
    ExplicitArgument
};
constexpr U MaxOps = 384, MaxBindings = 64, MaxDepth = 28;
struct Instruction {
    U node, op, type, a, b;
};
struct Fact {
    U site, def, type;
};
struct Result {
    U error, at, count, closures, calls, checks, instances;
    Instruction mir[MaxOps];
    Fact substitutions[MaxBindings];
};
struct Binding {
    U pat, slot;
};
static_assert(MaxBindings <= 64);
struct Compiler {
    Image q;
    Result &out;
    Binding *bindings;
    U bound, active_root, template_def, actual, in_closure;
    // Bits index the binding stack, not instruction slots. Inlined callees
    // and let bindings acquire fresh ownership even when sharing a slot.
    uint64_t moved = 0;
    HD static uint64_t bit(U index) { return uint64_t{1} << index; }

    HD U fail(Error code, U node) {
        if (!out.error) {
            out.error = code;
            out.at = node;
        }
        return 0;
    }
    HD U emit(U i, Op op, U type, U a = 0, U b = 0) {
        if (out.error)
            return 0;
        if (out.count + 1 >= MaxOps)
            return fail(Capacity, i);
        out.mir[++out.count] = {i, op, type, a, b};
        return out.count;
    }
    HD U ty(U slot) const { return out.mir[slot].type; }
    HD U expect(U i, U slot, U expected) {
        if (expected && ty(slot) != expected)
            return fail(Mismatch, i);
        return slot;
    }
    HD U enumeration(U owner) const {
        if (!owner || q.syntax(owner).tag != 2)
            return 0;
        U count = q.syntax(owner).count;
        if (count < 2 || count > 31)
            return 0;
        for (U j = 0; j < count; ++j)
            if (q.syntax(q.edges(owner)[j]).tag != 1)
                return 0;
        return EnumBase + owner;
    }
    HD U impl_type(U def) const {
        U owner = q.owner(def);
        if (!owner || q.syntax(owner).tag != 3)
            return 0;
        auto self = q.node(owner).aux;
        if (self >= q.p[3] || q.node(self).target != 1 || q.node(self).crate)
            return 0;
        return enumeration(q.owner(q.node(self).index));
    }
    HD U declared(U i) {
        auto &n = q.node(i);
        auto &s = q.syntax(i);
        if (!q.op(i, "Path"))
            return fail(Type, i);
        if (s.tag)
            return s.tag;
        if (template_def && n.target == 1 && !n.crate && n.index == template_def)
            return actual ? actual : U(Param);
        U t = n.crate         ? 0
              : n.target == 4 ? impl_type(n.index)
              : n.target == 1 ? enumeration(q.owner(n.index))
                              : 0;
        if (t)
            return t;
        return fail(Type, i);
    }
    HD U binding(U i) {
        auto &n = q.node(i);
        if (n.target == 2 && q.op(i, "Path"))
            for (U j = bound; j > 0; --j)
                if (n.index == bindings[j - 1].pat)
                    return j - 1;
        fail(Expression, i);
        return 0;
    }
    HD void bind(U pat, U slot) {
        if (bound == MaxBindings) {
            fail(Capacity, pat);
            return;
        }
        // The scalar path binds by value only. QIN4 also represents
        // reference bindings and subpatterns that require a match.
        auto s = q.syntax(pat);
        if (!q.op(pat, "Binding") || (s.tag != 1 && s.tag != 2) || s.count) {
            fail(Pattern, pat);
            return;
        }
        moved &= ~bit(bound);
        bindings[bound++] = {pat, slot};
    }
    HD U literal(U i, U expected) {
        auto s = q.syntax(i);
        U t = s.tag == Unsuffixed ? expected : s.tag;
        if (!t || t > U64 || (s.tag == Unsuffixed && t != U32 && t != U64))
            return fail(Type, i);
        if (t == U32 && s.high)
            return fail(Mismatch, i);
        return emit(i, Lit, t, s.low, s.high);
    }
    HD U pattern(U pat, U value, U &covered) {
        U result = 0;
        bool alternatives = q.op(pat, "Or");
        U n = alternatives ? q.syntax(pat).count : 1;
        for (U j = 0; j < n; ++j) {
            U arm = alternatives ? q.edges(pat)[j] : pat;
            if (!q.op(arm, "Expr") || q.syntax(arm).count != 1)
                return fail(Pattern, arm);
            U expr = *q.edges(arm), rhs = 0;
            if (ty(value) >= EnumBase) {
                U owner = ty(value) - EnumBase;
                auto &path = q.node(expr);
                for (U v = 0; v < q.syntax(owner).count; ++v) {
                    auto variant = q.syntax(q.edges(owner)[v]);
                    if (path.target == 1 && !path.crate && path.index == variant.high) {
                        rhs = emit(arm, Lit, ty(value), v);
                        covered |= 1u << v;
                    }
                }
                if (!rhs)
                    return fail(Pattern, expr);
            } else
                rhs = expect(arm, literal(expr, ty(value)), ty(value));
            U test = emit(arm, Eq, Bool, value, rhs);
            result = j ? emit(arm, Or, Bool, result, test) : test;
        }
        return result;
    }
    HD U loan(U i) {
        if (!q.op(i, "Unary") || !q.eq(q.node(i).name, "Deref") || q.syntax(i).count != 1)
            return fail(Expression, i);
        U slot = bindings[binding(*q.edges(i))].slot;
        return expect(i, slot, Unique);
    }

    HD U expr(U i, U expected, U depth, bool discriminant = false);
    HD U call(U i, U expected, U depth);
    HD U function(U index, U *args, U argc, U depth, U site);

    // Non-Copy template arguments move independently on each path.
    // The remaining generic places need conditional drops before the join.
    HD void drops(U i) {
        for (U j = bound; j > 0; --j) {
            auto &local = bindings[j - 1];
            if (ty(local.slot) == Param && !(moved & bit(j - 1))) {
                emit(i, Drop, Unit, local.slot);
                moved |= bit(j - 1);
            }
        }
    }
    HD U branch(U i, U cond, U yes, U no, U expected, U depth) {
        expect(i, cond, Bool);
        U fork = emit(i, JumpFalse, Unit, cond);
        U before = bound;
        uint64_t incoming = moved;
        U a = expr(yes, expected, depth + 1);
        if (ty(a) == Unique || ty(a) == Closure)
            return fail(Lifetime, yes);
        if (ty(a) == Param)
            drops(yes);
        bound = before;
        U join = emit(i, Join, ty(a), a);
        U end = emit(i, Jump, Unit);
        out.mir[fork].b = out.count + 1;
        uint64_t after_yes = moved;
        moved = incoming;
        U b = expr(no, ty(a), depth + 1);
        if (ty(b) == Param)
            drops(no);
        // A later read requires an initialized binding on both paths.
        moved |= after_yes;
        bound = before;
        emit(i, Join, ty(b), b, join);
        out.mir[end].b = out.count + 1;
        return join;
    }
};

HD U Compiler::function(U index, U *args, U argc, U depth, U site) {
    auto b = q.body(index);
    U i = b.decl;
    auto s = q.syntax(i);
    auto e = q.edges(i);
    if (q.eq(b.kind, "Const") && !args && s.count == 1 && s.tag == 1) {
        if (!q.op(b.value, "Lit"))
            return fail(Expression, b.value);
        return expr(b.value, declared(e[0]), depth + 1);
    }
    if (!q.eq(b.kind, "Fn") && !(q.eq(b.kind, "AssocFn") && impl_type(b.parent)))
        return fail(UnsupportedOwner, i);
    if (!s.tag || s.high || s.low > 1 || b.params > 8 || s.count != 2 * b.params + 1 + s.low)
        return fail(Signature, i);
    // In QIN2 substitutions here are inferred from argument types. An explicit
    // path argument anywhere in this owner needs its own obligation checks.
    for (U j = 0; !Typed && j < q.p[5]; ++j) {
        auto arg = q.arguments() + 3 * j;
        if (arg[2] != 5 && q.node(arg[0]).owner == b.def)
            return fail(ExplicitArgument, arg[1]);
    }
    if (args && b.params != argc)
        return fail(Call, site);
    if (s.low) {
        U param = e[s.count - 1];
        if (!q.syntax(param).tag)
            return fail(Signature, param);
        template_def = q.node(param).aux;
        if (Typed && args) {
            U sub = q.typed()[q.edges(site)[0]].args;
            actual = q.eq(sub, "[u32]") ? U32 : q.eq(sub, "[u64]") ? U64 : Unknown;
            if (!actual)
                return fail(Type, site);
        }
    }
    U base = bound;
    for (U j = 0; j < b.params; ++j) {
        U t = declared(e[2 * j + 1]);
        U arg;
        if (!args)
            arg = emit(i, Arg, t, j);
        else {
            if (t == Param) {
                t = actual = ty(args[j]);
                if (!actual || actual > U64)
                    return fail(Type, site);
            }
            arg = expect(site, args[j], t);
        }
        bind(e[2 * j], arg);
    }
    if (args && template_def) {
        if (!actual || out.instances == MaxBindings)
            return fail(Call, site);
        out.substitutions[out.instances++] = {site, b.def, actual};
    }
    U result = declared(e[2 * b.params]);
    U value = expr(b.value, result, depth + 1);
    drops(i);
    bound = base;
    return value;
}

HD U Compiler::call(U i, U expected, U depth) {
    U count = q.syntax(i).count;
    if (!count || count > 9 || template_def || in_closure)
        return fail(Call, i);
    auto e = q.edges(i);
    auto &fn = q.node(e[0]);
    U args[8];
    for (U j = 1; j < count; ++j)
        args[j - 1] = expr(e[j], Unknown, depth + 1);
    if (out.error)
        return 0;
    if (q.op(i, "MethodCall")) {
        if (count != 2 || ty(args[0]) < EnumBase)
            return fail(Call, i);
        U target = q.count();
        for (U j = 0; j < q.count(); ++j) {
            auto b = q.body(j);
            if (Typed && (q.typed()[i].crate || q.typed()[i].method != b.def))
                continue;
            if (q.eq(b.kind, "AssocFn") && q.node(b.decl).name == fn.name &&
                impl_type(b.parent) == ty(args[0])) {
                if (target != q.count())
                    return fail(Call, i);
                target = j;
            }
        }
        if (target == q.count() || q.body(target).def == active_root)
            return fail(Call, i);
        ++out.calls;
        return function(target, args, count - 1, depth, i);
    }
    if (fn.target == 2) {
        U index = binding(e[0]);
        auto &closure = bindings[index];
        U id = closure.slot;
        if (ty(id) != Closure || (moved & bit(index)))
            return fail(Call, i);
        U decl = out.mir[id].node;
        auto params = q.edges(decl);
        if (q.syntax(decl).count != count)
            return fail(Call, i);
        moved |= bit(index);
        U base = bound;
        for (U j = 1; j < count; ++j) {
            if (ty(args[j - 1]) > U64)
                return fail(Type, i);
            bind(params[j - 1], args[j - 1]);
        }
        in_closure = 1;
        U value = expr(params[count - 1], expected, depth + 1);
        bound = base;
        in_closure = 0;
        ++out.closures;
        return value;
    }
    if (fn.target == 1 && fn.crate && count == 2 && q.op(e[0], "Path")) {
        U selected = q.p[10];
        for (U j = 0; j < q.p[10]; ++j) {
            auto d = q.imports()[j];
            if (d.trait_crate == fn.crate && d.method == fn.index && d.receiver == ty(args[0])) {
                if (selected != q.p[10])
                    return fail(Call, i);
                selected = j;
            }
        }
        if (selected == q.p[10])
            return fail(Call, i);
        ++out.calls;
        return emit(i, Invoke, q.imports()[selected].result, args[0], selected);
    }
    if (fn.target != 1 || fn.crate || !q.op(e[0], "Path"))
        return fail(Call, i);
    U index = q.find(fn.index);
    if (index == q.count() || fn.index == active_root)
        return fail(Call, i);
    ++out.calls;
    U result = function(index, args, count - 1, depth, i);
    actual = template_def = 0;
    return result;
}

HD U Compiler::expr(U i, U expected, U depth, bool discriminant) {
    if (out.error)
        return 0;
    if (depth > MaxDepth)
        return fail(Capacity, i);
    auto &n = q.node(i);
    auto s = q.syntax(i);
    auto e = q.edges(i);
    if (!expected)
        expected = q.types[i];
    U slot = 0;
    ++out.checks;
    if (q.eq(n.kind, "Block")) {
        if (!s.tag || s.low + 1 != s.count)
            return fail(Expression, i);
        U before = bound;
        for (U j = 0; j < s.low && !out.error; ++j) {
            U stmt = e[j];
            auto operands = q.edges(stmt);
            U count = q.syntax(stmt).count;
            if (q.op(stmt, "Let") && (count == 2 || count == 3)) {
                if (template_def || !q.eq(q.node(operands[1]).kind, "Expr"))
                    return fail(Expression, stmt);
                U annotation = count == 3 ? declared(operands[2]) : U(Unknown);
                U init = expr(operands[1], annotation, depth + 1);
                if (ty(init) == Unit)
                    return fail(Type, stmt);
                bind(operands[0], init);
            } else if (q.op(stmt, "Semi") && count == 1)
                expr(operands[0], Unit, depth + 1);
            else
                return fail(Expression, stmt);
        }
        slot = expr(e[s.low], expected, depth + 1);
        if (ty(slot) == Unique || ty(slot) == Closure)
            return fail(Lifetime, i);
        for (U j = before; j < bound; ++j)
            if (ty(bindings[j].slot) == Closure && !(moved & bit(j)))
                return fail(Family, i);
        bound = before;
    } else if ((q.op(i, "Block") || q.op(i, "DropTemps")) && s.count == 1) {
        slot = expr(e[0], expected, depth + 1);
    } else if (q.op(i, "Path")) {
        U index = binding(i);
        auto &local = bindings[index];
        U t = ty(local.slot);
        if (t == Unique || t == Closure || (in_closure && q.syntax(local.pat).tag == 2))
            return fail(Lifetime, i);
        if (t == Param || t >= EnumBase) {
            if (in_closure)
                return fail(Family, i);
            if (moved & bit(index))
                return fail(Move, i);
            if (!discriminant)
                moved |= bit(index);
        }
        slot = emit(i, Read, t, local.slot);
    } else if (q.op(i, "Lit")) {
        slot = literal(i, expected);
    } else if (q.op(i, "Binary") && s.count == 2) {
        Op op = q.eq(n.name, "Add")      ? Add
                : q.eq(n.name, "Sub")    ? Sub
                : q.eq(n.name, "Mul")    ? Mul
                : q.eq(n.name, "BitXor") ? Xor
                : q.eq(n.name, "BitOr")  ? Or
                : q.eq(n.name, "BitAnd") ? And
                : q.eq(n.name, "Eq")     ? Eq
                : q.eq(n.name, "Ne")     ? Ne
                : q.eq(n.name, "Lt")     ? Lt
                : q.eq(n.name, "Le")     ? Le
                : q.eq(n.name, "Gt")     ? Gt
                : q.eq(n.name, "Ge")     ? Ge
                                         : None;
        if (q.eq(n.name, "And") || q.eq(n.name, "Or")) {
            bool and_then = q.eq(n.name, "And");
            U a = expr(e[0], Bool, depth + 1);
            U fork = emit(i, JumpFalse, Unit, a);
            U first = and_then ? expr(e[1], Bool, depth + 1) : emit(i, Lit, Bool, 1);
            U join = emit(i, Join, Bool, first);
            U end = emit(i, Jump, Unit);
            out.mir[fork].b = out.count + 1;
            U second = and_then ? emit(i, Lit, Bool, 0) : expr(e[1], Bool, depth + 1);
            emit(i, Join, Bool, second, join);
            out.mir[end].b = out.count + 1;
            return expect(i, join, expected);
        }
        if (!op)
            return fail(Expression, i);
        U a = expr(e[0], op >= Eq ? U(Unknown) : expected, depth + 1);
        U t = ty(a);
        U b = expr(e[1], t, depth + 1);
        if ((t != U32 && t != U64) && !(op >= Eq && (t == Char || t == Bool)))
            return fail(Type, i);
        slot = emit(i, op, op >= Eq ? U(Bool) : t, a, b);
    } else if (q.op(i, "Match") && s.count == 3) {
        // Supported patterns only inspect the tag of a direct place.
        // Computing a scrutinee (e.g. a call) still consumes its operands.
        U value = expr(e[0], Unknown, depth + 1, true);
        auto a = q.edges(e[1]), b = q.edges(e[2]);
        if (q.syntax(e[1]).count != 2 || q.syntax(e[2]).count != 2)
            return fail(Pattern, i);
        U covered = 0;
        U cond = pattern(a[0], value, covered);
        if (!q.op(b[0], "Wild")) {
            if (ty(value) < EnumBase)
                return fail(Pattern, i);
            pattern(b[0], value, covered);
            U variants = q.syntax(ty(value) - EnumBase).count;
            if (covered != (1u << variants) - 1)
                return fail(Pattern, i);
        }
        slot = branch(i, cond, a[1], b[1], expected, depth);
    } else if (q.op(i, "If") && s.count == 3) {
        U condition = expr(e[0], Bool, depth + 1);
        slot = branch(i, condition, e[1], e[2], expected, depth);
    } else if (q.op(i, "AddrOf") && s.tag == 2 && s.count == 1 && !in_closure) {
        auto local = bindings[binding(e[0])];
        if (q.syntax(local.pat).tag != 2)
            return fail(Immutable, i);
        if (ty(local.slot) != U64 && ty(local.slot) != U32)
            return fail(Type, i);
        slot = emit(i, Borrow, Unique, local.slot);
    } else if (q.op(i, "Unary") && q.eq(n.name, "Not") && s.count == 1) {
        U arg = expr(e[0], Bool, depth + 1);
        slot = emit(i, Xor, Bool, arg, emit(i, Lit, Bool, 1));
    } else if (q.op(i, "Unary") && !in_closure) {
        U ref = loan(i);
        slot = emit(i, Load, ty(out.mir[ref].a), ref);
    } else if (q.op(i, "Assign") && s.count == 2 && !in_closure) {
        U ref = loan(e[0]);
        U rhs = expr(e[1], ty(out.mir[ref].a), depth + 1);
        slot = emit(i, Store, Unit, ref, rhs);
    } else if (q.op(i, "Closure") && s.tag && !in_closure) {
        U child = q.find(n.aux);
        if (child == q.count() || q.body(child).root != active_root)
            return fail(Family, i);
        slot = emit(i, None, Closure);
    } else if (q.op(i, "Call") || q.op(i, "MethodCall"))
        slot = call(i, expected, depth);
    else
        return fail(Expression, i);
    return expect(i, slot, expected);
}

#include "../typed-analysis/views.cuh"

HD void analyze(Image q, U index, Result &out, Binding *locals) {
    Body b = q.body(index);
    if (q.eq(b.kind, "Closure"))
        return;
    Compiler c{q, out, locals, 0, b.def};
    if (Typed && q.eq(b.kind, "AssocFn") && !c.impl_type(b.parent) && b.params == 1 &&
        q.syntax(b.decl).count >= 2 && q.syntax(b.decl).tag) {
        Views{c, q, q.edges(b.decl)[0]}.lower(b);
        return;
    }
    U result = c.function(index, nullptr, 0, 0, b.decl);
    U children = 0;
    for (U j = 0; j < q.count(); ++j)
        if (q.body(j).root == b.def && q.eq(q.body(j).kind, "Closure"))
            ++children;
    if (children != out.closures)
        c.fail(Family, b.decl);
    c.emit(b.value, Return, c.ty(result), result);
}

// Straight-line non-escaping unique loans. A loan lasts until the last
// load/store through it. Reject crossings of control edges conservatively.
HD U check_loan(const Result &r, U j) {
    if (r.error || j > r.count || r.mir[j].op != Borrow)
        return 0;
    if (Typed) {
        // This IR has forward-only branches. A reverse pass per unique loan
        // solves live-in exactly on its CFG, including joins and nested ifs.
        U live[(MaxOps + 31) / 32]{};
        U conflict = 0;
        for (U k = r.count; k > j; --k) {
            auto x = r.mir[k];
            auto needed = [&](U at) { return at <= r.count && (live[at / 32] & (1u << (at % 32))); };
            bool after = (x.op != Jump && needed(k + 1)) ||
                         ((x.op == Jump || x.op == JumpFalse) && needed(x.b));
            if (after && x.a == r.mir[j].a && (x.op == Borrow || x.op == Read))
                conflict = k * 256 + (x.op == Borrow ? Overlap : BorrowedRead);
            if (after || ((x.op == Load || x.op == Store) && x.a == j))
                live[k / 32] |= 1u << (k % 32);
        }
        return conflict;
    }
    U end = j;
    for (U k = j + 1; k <= r.count; ++k)
        if ((r.mir[k].op == Load || r.mir[k].op == Store) && r.mir[k].a == j)
            end = k;
    for (U k = j + 1; k < end; ++k) {
        auto x = r.mir[k];
        if (x.op == JumpFalse || x.op == Jump)
            return k * 256 + Lifetime;
        if (x.a != r.mir[j].a)
            continue;
        if (x.op == Borrow)
            return k * 256 + Overlap;
        if (x.op == Read)
            return k * 256 + BorrowedRead;
    }
    return 0;
}
