#pragma once
#include "modules.hpp"

namespace bundle {
struct Lower : Read {
    const Catalog &p;
    Item &f;
    U *out;
    Ins *ir;
    __device__ Arg slot(U n) {
        if (!check(f.locals < MaxOps))
            return {};
        U i = f.locals++;
        out[f.types + i] = n | (n << 8) | (n << 16);
        return {8, i, 0, 0, n};
    }
    __device__ Arg num(U n, U size = 8) { return {1, n, 0, 0, size}; }
    __device__ U emit(Ins ins) {
        if (!check(f.count < MaxOps))
            return 0;
        ir[f.count] = ins;
        return f.count++;
    }
    __device__ void assign(Arg dst, Arg a) { emit({Copy, 0, bytes(dst) * 8, 0, 0, {a, {}, dst}}); }
    __device__ Arg binary(U op, Arg a, Arg b) {
        check(bytes(a) == bytes(b));
        Arg dst = slot(op >= Eq ? 1 : bytes(a));
        emit({op, 0, bytes(dst) * 8, bytes(a) * 8, 0, {a, b, dst}});
        return dst;
    }
    __device__ U block() {
        if (!check(f.nblocks < MaxOps))
            return 0;
        out[f.blocks + f.nblocks] = f.count;
        return f.nblocks++;
    }
    __device__ Arg call(U target, Arg a, Arg b = {}, Arg c = {}) {
        Arg result = slot(1);
        emit({Call, result.a, c.tag ? 3u : b.tag ? 2u : 1u, f.nblocks, target, {a, b, c}});
        block();
        return result;
    }
    __device__ U lookup(U first, U count) {
        U key = name();
        for (U j = first; ok && j < first + count; j++)
            if (same(p.defs[j].name, key))
                return j;
        check(false);
        return 0;
    }
    __device__ U comparison() {
        if (eat('<'))
            return Lt;
        if (eat('>'))
            return Gt;
        if (eat(LessEqual))
            return Le;
        if (eat(GreaterEqual))
            return Ge;
        if (eat(NotEqual))
            return Ne;
        need(Equal);
        return Eq;
    }
    __device__ Arg scalar(Arg receiver) {
        if (take("self"))
            return receiver;
        return num(literal(), 4);
    }
    // Disjunctions of conjunctions. Branch directly around unevaluated
    // arguments, patching both the true and false exits at the end.
    __device__ void predicate() {
        f.argc = 1;
        Arg result = slot(1), self = slot(4);
        U terms[32], n = 0;
        while (ok) {
            bool paren = eat('(');
            U first = n;
            while (ok) {
                if (!check(n < 32))
                    return;
                Arg value;
                if (peek() == Name && same(pos, p.nested)) {
                    advance();
                    need(PathSep);
                    U callee = lookup(p.methods + p.searches, p.wrappers);
                    need('(');
                    Arg a = scalar(self);
                    need(')');
                    value = call(callee, a);
                } else if (take("true"))
                    value = num(1, 1);
                else if (take("false"))
                    value = num(0, 1);
                else {
                    Arg a = scalar(self);
                    U op = comparison();
                    value = binary(op, a, scalar(self));
                }
                terms[n++] = emit({Branch, 0, 0, f.nblocks, 0, {value, num(1, 1)}});
                block();
                if (!eat(Both))
                    break;
            }
            if (!ok)
                return;
            if (paren)
                need(')');
            assign(result, num(1, 1));
            emit({Return});
            U next = block();
            for (U k = first; k < n; k++)
                ir[terms[k]].other = next;
            if (!eat(Either))
                break;
        }
        assign(result, num(0, 1));
        emit({Return});
    }
    __device__ void wrapper(const Def &d, U table) {
        f.argc = 1;
        Arg result = slot(1), c = slot(4);
        need("super");
        need(PathSep);
        U target = lookup(p.methods, p.searches);
        need('(');
        match(d.arg);
        need(',');
        U data = lookup(table, p.tables);
        need(')');
        if (!ok || !check(p.defs[data].width == p.defs[target].width))
            return;
        Arg address = slot(8);
        assign(address, {11, data + p.tables, 0, 0, 8});
        assign(result, call(target, c, {9, address.a, 0, 0, 8}, {9, address.a, 8, 0, 8}));
        emit({Return});
    }
    __device__ U ordering() {
        if (take("Less"))
            return 0;
        if (take("Greater"))
            return 2;
        need("Equal");
        return 1;
    }
    // Lift a capture and one tuple pattern. The specialization owns the
    // original slice, closure parameters are scalar projections of T.
    __device__ void closure(const Def &d) {
        f.argc = 3;
        Arg result = slot(1), c = slot(4), ptr = slot(8), index = slot(8);
        need("use");
        need("core");
        need(PathSep);
        need("cmp");
        need(PathSep);
        need("Ordering");
        need(PathSep);
        need('{');
        U mask = 0;
        for (U j = 0; j < 3; j++) {
            if (j)
                need(',');
            mask |= 1 << ordering();
        }
        need('}');
        need(';');
        check(mask == 7);
        match(d.other);
        need('.');
        need("binary_search_by");
        need('(');
        need('|');
        need('&');
        if (d.width == 8)
            need('(');
        U lo = name(), hi = 0;
        if (d.width == 8) {
            need(',');
            hi = name();
            need(')');
        }
        need('|');
        need('{');
        check(ok && !same(lo, d.arg) && (!hi || (!same(lo, hi) && !same(hi, d.arg))));
        auto operand = [&]() -> Arg {
            if (peek() == Char)
                return num(literal(), 4);
            U k = name();
            if (!ok)
                return {};
            if (same(k, d.arg))
                return c;
            bool upper = hi && same(k, hi);
            check(upper || same(k, lo));
            return {9, ptr.a, upper ? 4u : 0u, index.a + 1, (d.width << 16) | 4};
        };
        while (take("if")) {
            Arg lhs = operand();
            U op = comparison();
            Arg rhs = operand();
            Arg test = binary(op, lhs, rhs);
            U branch = emit({Branch, 0, 0, f.nblocks, 0, {test, num(1, 1)}});
            block();
            need('{');
            assign(result, num(ordering(), 1));
            need('}');
            emit({Return});
            ir[branch].other = block();
            need("else");
        }
        need('{');
        assign(result, num(ordering(), 1));
        need('}');
        emit({Return});
        need('}');
        need(')');
        need('.');
        need("is_ok");
        need('(');
        need(')');
    }
    __device__ void specialize(U closureId) {
        f.argc = 3;
        Arg result = slot(1), capture = slot(4), data = slot(8), length = slot(8);
        U names[16]{}, count = 0, labels[MaxOps]{};
        Arg args[16]{};
        U defined[MaxOps]{}, needed[MaxOps]{};
        auto write = [&](Arg dst, Arg value) {
            assign(dst, value);
            for (U j = 0; j < count; ++j)
                if (args[j].a == dst.a) defined[f.nblocks - 1] |= 1u << j;
        };
        auto var = [&](bool create) -> Arg {
            U key = pos;
            if (!check(peek() == Name))
                return {};
            advance();
            for (U j = 0; j < count; j++)
                if (same(key, names[j])) {
                    if (!create)
                        needed[f.nblocks - 1] |= (1u << j) & ~defined[f.nblocks - 1];
                    return args[j];
                }
            if (!check(create && count < 16))
                return {};
            names[count] = key;
            args[count] = slot(8);
            return args[count++];
        };
        auto operand = [&]() -> Arg {
            if (peek() == Number)
                return num(number());
            if (take("length"))
                return length;
            if (is("Equal") || is("Less") || is("Greater"))
                return num(ordering());
            return var(false);
        };
        auto label = [&]() {
            U key = pos;
            if (check(peek() == Name))
                advance();
            return key;
        };
        need("binary_search_by");
        need("T");
        need("F");
        need("is_ok");
        bool terminated = false;
        while (ok && pos < end) {
            if (take("label")) {
                if (!check(terminated && f.nblocks < MaxOps))
                    return;
                U name = label();
                for (U j = 1; ok && j < f.nblocks; ++j)
                    if (labels[j] && same(name, labels[j])) check(false);
                labels[block()] = name;
                terminated = false;
                continue;
            }
            if (!check(!terminated))
                return;
            if (take("branch")) {
                Arg a = operand();
                U op = take("eq") ? Eq : Gt;
                if (op == Gt)
                    need("gt");
                Arg cond = binary(op, a, operand());
                U yes = label(), no = label();
                emit({Branch, 0, 0, yes, no, {cond, num(1, 1)}});
                terminated = true;
            } else if (take("goto")) {
                emit({Goto, 0, 0, label()});
                terminated = true;
            } else if (take("return")) {
                bool yes = take("true");
                if (!yes)
                    need("false");
                assign(result, num(yes, 1));
                emit({Return});
                terminated = true;
            } else if (take("apply")) {
                Arg dst = var(true);
                need("F");
                Arg index = operand();
                // Untrusted template indices cannot cause out-of-bounds loads.
                Arg valid = binary(Lt, index, length);
                emit({Branch, 0, 0, f.nblocks + 1, f.nblocks, {valid, num(1, 1)}});
                block();
                emit({Unreachable});
                block();
                write(dst, call(closureId, capture, data, index));
            } else if (take("init") || take("copy")) {
                Arg dst = var(true);
                write(dst, operand());
            } else {
                U op = take("sub") ? Sub : take("div") ? Div : Add;
                if (op == Add)
                    need("add");
                Arg dst = var(true), a = operand(), b = operand();
                if (op == Div)
                    check(b.tag == 1 && b.a);
                write(dst, binary(op, a, b));
            }
        }
        if (!ok || !check(terminated))
            return;
        for (U pc = 0; pc < f.count; pc++) {
            auto &ins = ir[pc];
            if (ins.op != Branch && ins.op != Goto)
                continue;
            auto resolve = [&](U &key) {
                if (key < f.nblocks)
                    return;
                for (U j = 1; j < f.nblocks; j++)
                    if (labels[j] && same(key, labels[j])) {
                        key = j;
                        return;
                    }
                check(false);
            };
            resolve(ins.aux);
            if (ins.op == Branch)
                resolve(ins.other);
        }
        if (!ok) return;
        // A lexical definition can be skipped by a goto. Intersect incoming
        // definitions on every reachable edge, including loop backedges.
        U incoming[MaxOps]{};
        for (U j = 1; j < f.nblocks; ++j) incoming[j] = ~0u;
        bool changed;
        do {
            changed = false;
            for (U j = 0; j < f.nblocks; ++j) {
                U end = j + 1 == f.nblocks ? f.count : out[f.blocks + j + 1];
                auto &tail = ir[end - 1];
                auto edge = [&](U successor) {
                    U before = incoming[successor];
                    incoming[successor] &= incoming[j] | defined[j];
                    changed |= before != incoming[successor];
                };
                if (tail.op == Goto || tail.op == Branch || tail.op == Call) edge(tail.aux);
                if (tail.op == Branch) edge(tail.other);
            }
        } while (changed);
        for (U j = 0; j < f.nblocks; ++j) check(!(needed[j] & ~incoming[j]));
    }
    __device__ void table(const Def &d, U index, Item &slice) {
        need('[');
        U count = 0;
        U base = DataBase + index * DataWords;
        while (ok && pos < end) {
            if (!check(count < MaxRows))
                return;
            if (d.width == 8)
                need('(');
            out[base + count * d.width / 4] = literal();
            if (d.width == 8) {
                need(',');
                out[base + 2 * count + 1] = literal();
                need(')');
            }
            count++;
            if (!eat(','))
                break;
        }
        finish_table(d, index, slice, count);
    }
    __device__ void finish_table(const Def &d, U index, Item &slice, U count) {
        U base = DataBase + index * DataWords;
        f.body = base;
        f.kind = 2;
        f.first = 4;
        f.count = count * d.width;
        slice.body = base + 2 * MaxRows;
        slice.kind = 2;
        slice.count = 16;
        slice.first = 8;
        slice.locals = U(&f - reinterpret_cast<Item *>(out + 6)) + 1;
        for (U i = 0; i < 4; i++)
            out[slice.body + i] = i == 2 ? count : 0;
    }
};
__device__ void lower_one(const U *raw, const Token *tokens, const Catalog *prog, U *out,
                          Status *status, U id, const TokenIndex *index = nullptr) {
    auto &p = *prog;
    // Resolution publishes a nonzero count only for a valid module. Do not
    // stop on a peer's error. All bodies compete for the minimum source offset.
    if (id >= p.count || p.count > MaxItems)
        return;
    const char *s = reinterpret_cast<const char *>(raw + 14);
    if (!id)
        *reinterpret_cast<Header *>(out) = {Typed, Words, p.count, p.count * MaxOps, 1, 0};
    U search = p.methods, wrapper = search + p.searches, table = wrapper + p.wrappers;
    U templateBase = table + 2 * p.tables, closure = templateBase + p.searches;
    U def = id >= templateBase       ? search + (id - templateBase) % p.searches
            : id >= table + p.tables ? id - p.tables
                                     : id;
    auto d = p.defs[def];
    U base = 6 + 12 * MaxItems + id * ItemWords;
    auto items = reinterpret_cast<Item *>(out + 6);
    Item &f = items[id];
    f.name = base;
    f.visibility = id < p.methods ? 0 : 2;
    char *name = reinterpret_cast<char *>(out + base);
    auto append = [&](const char *v, U len) {
        for (U j = 0; j < len; j++)
            name[f.length++] = v[j];
    };
    append("g32", 3);
    append(s - 32, 32);
    append("_", 1);
    if (id < p.methods)
        append("char_bool_", 10);
    else {
        name[f.length++] = 'a' + id;
        append(id >= closure        ? "_closure_"
               : id >= templateBase ? "_generic_"
                                    : "_",
               id >= templateBase ? 9 : 1);
    }
    append(s + d.name, tokens[d.name].len);
    name[f.length++] = 0;
    auto put = [&](U value) {
        for (U k = 0; k < 4; k++)
            name[f.length++] = value >> (8 * k);
    };
    if (id < p.methods)
        put(d.name);
    if (!id) {
        append("API4", 4);
        put(p.mask);
        put(p.methods);
        put(p.trait);
        put(tokens[p.trait].len);
        put(p.constant);
        put(tokens[p.constant].len);
        for (U value : p.version)
            put(value);
    }
    if (id >= table + p.tables && id < templateBase)
        return;
    f.kind = 1;
    f.types = base + 48;
    f.blocks = f.types + MaxOps;
    f.body = f.blocks + MaxOps;
    f.first = id * MaxOps;
    U start = d.start, end = d.end;
    bool specialize = id >= templateBase && id < closure;
    if (specialize) {
        auto file = p.files[p.n - 1];
        start = file.start;
        end = file.end;
    }
    Lower m{{{s, tokens, start, end}, status}, p, f, out, reinterpret_cast<Ins *>(out + f.body)};
#ifdef GRAPH_IDENTIFIERS
    if (index)
        m.identifier = index->squareRank;
#endif
    m.skip();
    if (id >= table && id < templateBase) {
        if (index) {
            // Independent row lanes validate every token and fill the data.
            m.finish_table(d, id - table, items[id + p.tables], min(index->entries(d), MaxRows));
            return;
        }
        m.table(d, id - table, items[id + p.tables]);
    } else {
        m.block();
        if (specialize)
            m.specialize(id + p.searches);
        else {
            m.need('{');
            if (id < search)
                m.predicate();
            else if (id < wrapper) {
                U generic = templateBase + (id - search);
                f.argc = 3;
                Arg result = m.slot(1), a = m.slot(4), ptr = m.slot(8), len = m.slot(8);
                m.assign(result, m.call(generic, a, ptr, len));
                m.emit({Return});
            } else if (id < table)
                m.wrapper(d, table);
            else
                m.closure(d);
        }
    }
    m.check(m.pos == end || (id >= search && id < wrapper));
}
__global__ void lower_bundle(const U *raw, const Token *tokens, const Catalog *prog, U *out,
                             Status *status) {
    lower_one(raw, tokens, prog, out, status, threadIdx.x + blockIdx.x * blockDim.x);
}
} // namespace bundle
