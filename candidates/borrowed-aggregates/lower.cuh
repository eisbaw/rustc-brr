#pragma once
#include "declarations.cuh"

namespace aggregate {

// One SSA id names a register or a pair. Project is a place, not a copy of
// the iterator. No type in this subset owns a resource with a destructor.
enum Operation : U {
    Nop,
    Input,
    Literal,
    Address,
    Project,
    Aggregate,
    Borrow,
    BorrowMut,
    EndLoan,
    Local,
    Length,
    EmptyStr,
    IterFromStr,
    View,
    DuplicateIter,
    Advance,
    OrElse,
    Subtract,
    BranchNone,
    BranchFalse,
    Payload,
    ExitScope,
    Return
};
constexpr U Limit = 96;
struct Op {
    U node;
    Operation code;
    Ty type;
    U a, b;
};
struct Function {
    U error, at, count, words;
    Op ops[Limit];
    U offsets[Limit];
};
struct Variable {
    U pattern, slot;
};

struct Lower {
    Query q;
    const Signature *signatures;
    Signature sig;
    Body body;
    Function &f;
    Evidence *facts;
    Variable vars[32];
    U count;
    U moved;

    HD U fail(U node, U code = 9999) {
        if (!f.error) {
            f.at = node;
            f.error = code; // 9999 is unsupported, not a rustc diagnostic
        }
        return 0;
    }
    HD U emit(U i, Operation code, Ty type, U a = 0, U b = 0) {
        if (f.error)
            return 0;
        if (f.count + 1 >= Limit)
            return fail(i);
        f.ops[++f.count] = {i, code, type, a, b};
        return f.count;
    }
    HD Ty ty(U slot) const { return f.ops[slot].type; }
    HD void bind(U i, U slot) {
        auto s = q.syntax(i);
        if (!q.op(i, "Binding") || s.count || !s.tag || s.tag > 2 || count == 32)
            fail(i);
        else
            vars[count++] = {i, slot};
    }
    HD U path(U i, bool place) {
        auto n = q.node(i);
        if (n.target == 2) {
            for (U j = 0; j < count; ++j) {
                if (vars[j].pattern != n.index)
                    continue;
                U slot = vars[j].slot;
                if (moved & (1u << j))
                    return fail(i, 382);
                if (!place && (ty(slot) == Chars || ty(slot) == MutChars))
                    moved |= 1u << j;
                return slot;
            }
        }
        if (n.target == 1 && !n.crate) {
            U j = q.find(n.index);
            if (j < q.count() && !signatures[j].record && signatures[j].result == Char)
                return emit(i, Literal, Char, q.syntax(q.body(j).value).low);
        }
        return fail(i);
    }
    HD U field(U i, U name) {
        for (U j = 0; j < q.syntax(sig.record).count; ++j)
            if (q.node(q.edge(sig.record, j)).name == name && (!q.control || q.control[i].field == j + 1)) {
                facts[i].field = j + 1;
                return j + 1;
            }
        return fail(i);
    }
    HD void adjust(U i, Ty t, Adjustment adjustment) {
        facts[i].after = t;
        facts[i].adjustment = adjustment;
    }
    HD U method(U i, U depth) {
        U name = q.edge(i), receiver = q.edge(i, 1);
        U slot = expr(receiver, depth + 1, true);
        Ty self = ty(slot);
        if (f.error)
            return 0;
        auto &v = facts[i];
        U argc = q.syntax(i).count - 2;
        if (self == Shared || self == Mut) {
            for (U j = 0; j < q.count(); ++j) {
                auto s = signatures[j];
                auto target = q.body(j);
                if (s.record != sig.record || !s.result || q.node(target.decl).name != q.node(name).name ||
                    !q.allows(i, 0, target.def))
                    continue;
                if (argc || target.params != 1 || s.param[0] != Shared ||
                    (s.result != Chars && s.result != Usize))
                    return fail(name);
                v.method = target.def;
                v.substitution = Erased;
                adjust(receiver, Shared, Reborrow);
                U ref = emit(receiver, Borrow, Shared, slot);
                U value = emit(i, Local, s.result, ref, j);
                emit(i, EndLoan, Unit, ref);
                return value;
            }
        }
        auto c = q.resolve(i, self);
        if (!c.method)
            return fail(name, 599);
        v.method = c.method;
        v.crate = c.crate;
        bool advance = c.method == Nth || c.method == Next;
        bool extra = c.method == Nth || c.method == UnwrapOr;
        if (argc != unsigned(extra))
            return fail(name, 61);
        if (advance && f.ops[slot].code == Project && ty(f.ops[slot].a) != Mut)
            return fail(receiver, 596);
        if (advance && self == Chars && q.node(receiver).target == 2 &&
            q.syntax(q.node(receiver).index).tag != 2)
            return fail(receiver, 596);
        U loan = 0;
        if (self == Str) {
            adjust(receiver, Str, Reborrow);
            loan = emit(receiver, Borrow, Str, slot);
        } else if (self == Chars || self == MutChars) {
            if (self == MutChars && !advance)
                return fail(receiver);
            auto t = advance ? MutChars : RefChars;
            adjust(receiver, t, advance ? AutoMut : AutoShared);
            loan = emit(receiver, advance ? BorrowMut : Borrow, t, slot);
            v.substitution = c.method == AsStr ? Erased : Iter;
        }
        U arg = extra ? expr(q.edge(i, 2), depth + 1) : 0;
        if (extra && ty(arg) != (c.method == Nth ? Usize : Char))
            return fail(q.edge(i, 2), 308);
        U result = 0;
        switch (c.method) {
        case StrLen:
            result = emit(i, Length, Usize, loan);
            break;
        case StrEmpty:
            result = emit(i, EmptyStr, Bool, loan);
            break;
        case StrChars:
            result = emit(i, IterFromStr, Chars, loan);
            break;
        case AsStr:
            result = emit(i, View, Str, loan);
            break;
        case Clone:
            result = emit(i, DuplicateIter, Chars, loan);
            break;
        case Next:
        case Nth:
            result = emit(i, Advance, Option, loan, arg);
            break;
        case UnwrapOr:
            v.substitution = Scalar;
            result = emit(i, OrElse, Char, slot, arg);
            break;
        default:
            return fail(name);
        }
        if (loan)
            emit(i, EndLoan, Unit, loan);
        return result;
    }
    HD U call(U i, U depth) {
        U path = q.edge(i);
        U arg = expr(q.edge(i, 1), depth + 1);
        if (!q.op(path, "Path"))
            return fail(i);
        Ty fn, result;
        if (q.intrinsic(path, TryBranch) && ty(arg) == Option) {
            fn = FnBranch;
            result = Branch;
        } else if (q.intrinsic(path, FromResidual) && ty(arg) == Residual) {
            fn = FnResidual;
            result = Option;
        } else if (q.intrinsic(path, Some) && ty(arg) == Char) {
            fn = FnSome;
            facts[path].substitution = Scalar;
            result = Option;
        } else {
            return fail(i);
        }
        facts[path].before = facts[path].after = fn;
        return emit(i, Payload, result, arg);
    }
    HD U arm(U arm, U value, Core variant, Ty payload, U depth) {
        U pat = q.edge(arm);
        if (q.syntax(arm).count != 2 || !q.intrinsic(pat, variant) || !q.op(pat, "Struct") ||
            q.syntax(pat).count != 1)
            return fail(arm);
        U binding = q.edge(q.edge(pat));
        U prior = count;
        bind(binding, emit(arm, Payload, payload, value));
        U v = expr(q.edge(arm, 1), depth + 1);
        count = prior;
        return v;
    }
    HD U match(U i, U depth) {
        U cond = expr(q.edge(i), depth + 1);
        if (ty(cond) != Branch)
            return fail(i);
        U test = emit(i, BranchNone, Unit, cond);
        U stop = arm(q.edge(i, 1), cond, Break, Residual, depth);
        if (ty(stop) != Never)
            return fail(i);
        f.ops[test].b = f.count + 1;
        U result = arm(q.edge(i, 2), cond, Continue, Char, depth);
        adjust(q.edge(q.edge(i, 1), 1), ty(result), Coerce);
        return result;
    }
    HD U block(U i, U depth) {
        auto s = q.syntax(i);
        if (!q.kind(i, "Block") || !s.tag || s.low > s.count || s.count - s.low > 1)
            return fail(i);
        for (U j = 0; j < s.low; ++j) {
            U stmt = q.edge(i, j);
            if (q.op(stmt, "Let") && q.syntax(stmt).count == 2 && q.syntax(stmt).tag) {
                U value = expr(q.edge(stmt, 1), depth + 1);
                bind(q.edge(stmt), value);
            } else if (q.syntax(stmt).count == 1 && !q.op(stmt, "Let")) {
                expr(q.edge(stmt), depth + 1);
            } else {
                return fail(stmt);
            }
            if (f.error)
                return 0;
        }
        if (s.count == s.low)
            return emit(i, ExitScope, Unit);
        return expr(q.edge(i, s.low), depth + 1);
    }
    HD U expr(U i, U depth, bool place = false) {
        if (f.error)
            return 0;
        auto n = q.node(i);
        if (depth > 24 || n.owner != body.def || !q.kind(i, "Expr"))
            return fail(i);
        auto s = q.syntax(i);
        auto edges = q.edges(i);
        U value = 0;
        if (q.op(i, "Block") && s.count == 1) {
            value = block(edges[0], depth);
        } else if (q.op(i, "DropTemps") && s.count == 1) {
            value = expr(edges[0], depth + 1);
        } else if (q.op(i, "Path")) {
            value = path(i, place);
        } else if (q.op(i, "Lit") && s.tag == 2) {
            value = emit(i, Literal, Char, s.low);
        } else if (q.op(i, "MethodCall") && s.count >= 2 && s.count <= 3) {
            value = method(i, depth);
        } else if (q.op(i, "Field") && s.count == 1) {
            U base = expr(edges[0], depth + 1, true);
            if (ty(base) != Shared && ty(base) != Mut)
                return fail(i);
            adjust(edges[0], Record, Deref);
            U index = field(i, n.name);
            if (index == 2 && !place)
                return fail(i, 507);
            value = emit(i, Project, index == 1 ? Usize : Chars, base, index - 1);
        } else if (q.op(i, "Struct") && n.target == 1 && !n.crate && q.owner(n.index) == sig.record &&
                   sig.record && s.count == 2) {
            U values[3]{};
            for (U j = 0; j < 2; ++j) {
                U v = expr(edges[j], depth + 1);
                U k = field(edges[j], q.node(q.node(edges[j]).parent).name);
                if (!k || values[k] || ty(v) != (k == 1 ? Usize : Chars))
                    return fail(i);
                values[k] = v;
            }
            value = emit(i, Aggregate, Record, values[1], values[2]);
        } else if (q.op(i, "Binary") && q.eq(n.name, "Sub") && s.count == 2) {
            U a = expr(edges[0], depth + 1);
            U b = expr(edges[1], depth + 1);
            if (ty(a) != Usize || ty(b) != Usize)
                return fail(i, 308);
            value = emit(i, Subtract, Usize, a, b);
        } else if (q.op(i, "Call") && s.count == 2) {
            value = call(i, depth);
        } else if (q.op(i, "Ret") && s.count == 1) {
            U v = expr(edges[0], depth + 1);
            if (ty(v) != sig.result || ty(v) != Option)
                return fail(i);
            emit(i, ExitScope, Unit);
            value = emit(i, Return, Never, v);
        } else if (q.op(i, "Match") && s.count == 3) {
            value = match(i, depth);
        } else if (q.op(i, "If") && s.count == 2) {
            U cond = expr(edges[0], depth + 1);
            if (ty(cond) != Bool)
                return fail(i);
            U test = emit(i, BranchFalse, Unit, cond);
            // One arm can move a value. A later use is only valid if it
            // remains available on every incoming path (union of moves).
            U then = expr(edges[1], depth + 1);
            if (ty(then) != Unit)
                return fail(i);
            f.ops[test].b = f.count + 1;
            value = emit(i, ExitScope, Unit);
        } else if (q.op(i, "AddrOf") && s.tag == 2 && s.count == 1) {
            U target = expr(edges[0], depth + 1, true);
            auto ref = f.ops[target];
            if (ref.code != Project || ref.type != Chars || ty(ref.a) != Mut)
                return fail(i);
            value = emit(i, BorrowMut, MutChars, target);
        } else {
            return fail(i);
        }
        facts[i].before = facts[i].after = ty(value);
        return value;
    }
    HD void run() {
        if (!sig.result)
            return void(fail(body.decl));
        U reg = 0;
        for (U j = 0; j < body.params; ++j) {
            U pattern = q.edge(body.decl, 2 * j);
            bind(pattern, emit(pattern, Input, sig.param[j], reg));
            reg += sig.param[j] == Str ? 2 : 1;
        }
        U v = expr(body.value, 0);
        if (ty(v) != sig.result)
            return void(fail(body.value, 308));
        emit(body.value, ExitScope, Unit);
        emit(body.value, Return, Never, v);
    }
};

HD void analyze_body(Query q, const Signature *s, U j, Function *f, Evidence *facts) {
    Lower pass{q, s, s[j], q.body(j), f[j], facts};
    pass.run();
}

// Lifetime of an explicit &mut field ends after its last reborrow. The
// supported control flow is acyclic and has no joins carrying references.
// A loan covers the base and a projection, or every field when borrowing
// the whole base. Reborrowing an existing reference keeps the parent live.
struct Place {
    U base, field;
};
HD Place place(const Function &f, U k) {
    auto op = f.ops[k];
    if (op.code == Project)
        return {op.a, op.b + 1};
    return {k, 0};
}
HD U conflict(const Function &f, U k) {
    if (k > f.count || f.error)
        return 0;
    auto b = f.ops[k];
    if (b.code != Borrow && b.code != BorrowMut)
        return 0;
    auto p = place(f, b.a);
    for (U j = 1; j < k; ++j) {
        auto a = f.ops[j];
        if (a.code != BorrowMut && (a.code != Borrow || b.code != BorrowMut))
            continue;
        auto other = place(f, a.a);
        if (other.base != p.base || (other.field && p.field && other.field != p.field))
            continue;
        for (U z = k + 1; z <= f.count; ++z) {
            auto use = f.ops[z];
            if (use.a == j && (use.code == BorrowMut || use.code == EndLoan))
                return a.code == BorrowMut && b.code == BorrowMut ? 499 : 502;
        }
    }
    return 0;
}
} // namespace aggregate
