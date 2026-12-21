#pragma once

// A borrowed byte view is (address, length). A record uses declaration
// order, one slot per scalar. The test ABI passes a pointer to writable
// storage for returns wider than one slot. These are not Rust layouts.
struct Value {
    U x, y, z;
};

struct Views {
    Compiler &c;
    Image q;
    U pattern;
    Value input;

    HD bool view(HostType type, U reference) const {
        if (!type.record || type.reference != reference)
            return false;
        U decl = q.owner(type.record);
        if (!decl || q.syntax(decl).tag != 4 || q.syntax(decl).count != 2)
            return false;
        auto fields = q.edges(decl);
        return q.eq(q.syntax(fields[0]).tag, "usize") &&
               q.eq(q.syntax(fields[1]).tag, "std::str::Chars<'{erased}>");
    }

    HD Value fail(U i) {
        c.fail(Expression, i);
        return {};
    }
    HD Value visit(U i, U depth) {
        if (depth > MaxDepth || c.out.error)
            return fail(i);
        ++depth;
        ++c.out.checks;
        auto t = q.typed()[i];
        auto s = q.syntax(i);
        auto e = q.edges(i);
        auto n = q.node(i);
        if (((q.eq(n.kind, "Block") && s.tag) || q.op(i, "Block")) && s.count == 1)
            return visit(e[0], depth);
        if (q.op(i, "Path") && n.target == 2 && n.index == pattern)
            return input;
        if (q.op(i, "Lit") && t.scalar == Char)
            return {c.literal(i, Char)};
        if (q.op(i, "Struct") && s.count == 2 && view(t, 0)) {
            auto a = visit(e[0], depth);
            auto b = visit(e[1], depth);
            if (q.typed()[e[0]].field == 2) {
                auto swap = a;
                a = b;
                b = swap;
            }
            if (!a.x || a.y || !b.y || b.z)
                return fail(i);
            return {a.x, b.x, b.y};
        }
        if (q.op(i, "Field") && s.count == 1 &&
            view(q.typed()[e[0]], 1)) {
            auto ptr = visit(e[0], depth);
            if (t.field == 1 && q.eq(t.before, "usize"))
                return {c.emit(i, FieldLoad, U64, ptr.x, 0)};
            if (t.field == 2 && q.eq(t.before, "std::str::Chars<'{erased}>"))
                return {c.emit(i, FieldLoad, U64, ptr.x, 1), c.emit(i, FieldLoad, U64, ptr.x, 2)};
        }
        if (q.op(i, "MethodCall") && s.count == 2 && t.crate) {
            auto receiver = visit(e[1], depth);
            if (!receiver.y || receiver.z)
                return fail(i);
            ++c.out.calls;
            if (q.eq(t.path, "core::str::<impl str>::len"))
                return {receiver.y};
            if (q.eq(t.path, "core::str::<impl str>::is_empty"))
                return {c.emit(i, Eq, Bool, receiver.y, c.emit(i, Lit, U64))};
            if (q.eq(t.path, "core::str::<impl str>::chars") ||
                q.eq(t.path, "std::str::Chars::<'a>::as_str") ||
                (q.eq(t.path, "std::clone::Clone::clone") &&
                 q.eq(t.args, "[std::str::Chars<'{erased}>]")))
                return receiver;
        }
        if (q.op(i, "Binary") && s.count == 2 && q.eq(n.name, "Sub") && q.eq(t.before, "usize")) {
            auto lhs = visit(e[0], depth);
            auto rhs = visit(e[1], depth);
            return {c.emit(i, Sub, U64, lhs.x, rhs.x)};
        }
        return fail(i);
    }

    HD void lower(Body b) {
        U ty = q.typed()[pattern].before;
        U result = q.typed()[b.value].before;
        bool wide = view(q.typed()[b.value], 0) ||
                    q.eq(result, "std::str::Chars<'{erased}>");
        U dest = wide ? c.emit(b.decl, Arg, U64, 0) : 0;
        input.x = c.emit(b.decl, Arg, U64, wide);
        if (q.eq(ty, "&'{erased} str"))
            input.y = c.emit(b.decl, Arg, U64, wide + 1);
        else if (!view(q.typed()[pattern], 1))
            c.fail(UnsupportedOwner, b.decl);
        auto v = visit(b.value, 0);
        if (wide != bool(v.y) || !v.x)
            c.fail(Type, b.value);
        if (wide) {
            c.emit(b.value, FieldStore, Unit, dest, v.x);
            c.emit(b.value, FieldStore, Unit, dest, v.y | (1u << 16));
            if (v.z)
                c.emit(b.value, FieldStore, Unit, dest, v.z | (2u << 16));
        }
        c.emit(b.value, Return, U64, wide ? dest : v.x);
    }
};
