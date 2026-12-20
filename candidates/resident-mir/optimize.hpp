#pragma once
#include "aarch64.hpp"

// Pure, wrapping scalar MIR only. Each exporting block owns one arena. Interpret
// both paths of an acyclic branch, merging the return values (not local slots).
// A budget miss abandons the entire attempt before the normal selector runs.
struct Optimizer {
    static constexpr U Nodes = 192, Depth = 16, Steps = 512;
    enum : U { Input = Return + 1, Literal, Select, Shift };
    struct Expr {
        U op, x, y, cond;
        DEVICE Wide value() const { return (Wide(y) << 32) | x; }
    };
    struct Frame {
        U def, pc, values[MaxLocals], test, yes;
        DEVICE void init(U index) {
            def = index;
            pc = test = yes = 0;
            for (auto &v : values) v = 0;
        }
    };
    Frame frames[Depth];
    Expr nodes[Nodes];
    U count;
    U reg[Nodes];

    // Index zero signals failure (including an uninitialized local).
    DEVICE U intern(U op, U x, U y = 0, U cond = 0) {
        for (U i = 1; i < count; ++i) {
            auto a = nodes[i];
            if (a.op == op && a.x == x && a.y == y && a.cond == cond) return i;
        }
        if (count == Nodes) return 0;
        nodes[count] = {op, x, y, cond};
        return count++;
    }
    DEVICE U literal(Wide n) { return intern(Literal, U(n), U(n >> 32)); }
    DEVICE U read(Frame &f, Operand v) {
        return v.literal ? literal(bits(v)) : f.values[v.low];
    }
    DEVICE U choice(U test, U yes, U no) {
        if (!test || !yes || !no) return 0;
        if (yes == no) return yes;
        if (nodes[test].op == Literal) return nodes[test].value() ? yes : no;
        return intern(Select, yes, no, test);
    }

    // Normalize (a + c) + (b + d) to (a + b) + (c + d) modulo 2^64.
    DEVICE U sum(U x, U y) {
        Wide offset = 0;
        if (nodes[x].op == Add && nodes[nodes[x].y].op == Literal) {
            offset += nodes[nodes[x].y].value();
            x = nodes[x].x;
        }
        if (nodes[y].op == Add && nodes[nodes[y].y].op == Literal) {
            offset += nodes[nodes[y].y].value();
            y = nodes[y].x;
        }
        if (nodes[x].op == Literal) {
            offset += nodes[x].value();
            x = y;
        } else if (nodes[y].op == Literal) {
            offset += nodes[y].value();
        } else if (x == y) {
            auto a = nodes[x];
            x = a.op == Shift
                ? (a.y == 63 ? literal(0) : intern(Shift, a.x, a.y + 1))
                : intern(Shift, x, 1);
        } else {
            x = intern(Add, x, y);
        }
        if (!offset || !x) return x;
        if (nodes[x].op == Literal) return literal(nodes[x].value() + offset);
        U n = literal(offset);
        return n ? intern(Add, x, n) : 0;
    }
    DEVICE U binary(U op, U x, U y) {
        if (!x || !y) return 0;
        auto a = nodes[x], b = nodes[y];
        if (op == Sub && b.op == Literal) {
            op = Add;
            y = literal(-b.value());
            if (!y) return 0;
            b = nodes[y];
        }
        if (op == Add) {
            if (a.op == Select && b.op == Select && a.cond == b.cond) {
                U yes = sum(a.x, b.x);
                U no = sum(a.y, b.y);
                return choice(a.cond, yes, no);
            }
            return sum(x, y);
        }
        return intern(op, x, y);
    }

    // Recognize a natural counted loop with only the arguments live at the
    // header. The zero-trip exit must return x unchanged. The back edge must
    // deliver n - 1 and a new x. Both are proved from symbolic values.
    DEVICE bool returns_x(Program p, Frame &f, U bb) {
        const auto &d = p.def(f.def);
        U pc = p.start(d, bb);
        U result = f.values[0];
        while (pc < d.count) {
            auto s = p.at(d, pc++);
            if (s.op == Return) return result == 1;
            if (s.op != Copy || s.dst != 0 || s.src[0].literal || !s.src[0].low) return false;
            result = f.values[s.src[0].low];
        }
        return false;
    }

    template<U N>
    DEVICE U trace(Program p, U id, const BodyStorage<N> &body, bool &loop) {
        count = 1;
        U depth = 0;
        frames[0].init(id);
        frames[0].values[1] = intern(Input, 0);
        frames[0].values[2] = intern(Input, 1);
        auto first = p.at(p.def(id), 0);
        U header = first.op == Jump ? p.start(p.def(id), first.next) : MaxOps;
        for (U step = 0; step < Steps; ++step) {
            auto &f = frames[depth];
            const Def &d = p.def(f.def);
            if (loop && !depth && f.pc == header) {
                U dec = f.values[2];
                if (!dec || nodes[dec].op != Add || nodes[dec].x != 2 ||
                    nodes[nodes[dec].y].op != Literal || nodes[nodes[dec].y].value() != ~Wide(0))
                    return 0;
                return f.values[1];
            }
            auto s = p.at(d, f.pc);
            if (s.op == Jump) {
                f.pc = p.start(d, s.next);
            } else if (s.op == Call) {
                // Public Rust roots carry #[inline(never)]. Only inline helpers.
                if (s.other < p.words[3] || depth + 1 == Depth) return 0;
                auto &child = frames[++depth];
                child.init(s.other);
                for (U i = 0; i < s.argc; ++i)
                    if (!(child.values[i + 1] = read(f, s.src[i]))) return 0;
            } else if (s.op == Branch) {
                U test = read(f, s.src[0]);
                if (!test) return 0;
                auto condition = nodes[test];
                if (!depth && !loop && header != MaxOps &&
                    !(body.live[header] & ~(bit(1) | bit(2))) &&
                    condition.op == Gt && condition.x == 2 &&
                    nodes[condition.y].op == Literal && !nodes[condition.y].value() &&
                    returns_x(p, f, s.next)) {
                    loop = true;
                    f.pc = p.start(d, s.other);
                    continue;
                }
                if (depth + 1 == Depth || (loop && !depth)) return 0;
                f.test = test;
                f.yes = 0;
                auto &child = frames[++depth];
                child = f;
                child.pc = p.start(d, s.other);
            } else if (s.op == Return) {
                U result = f.values[0];
                if (!result) return 0;
                for (;;) {
                    if (!depth) return loop ? 0 : result;
                    auto &parent = frames[--depth];
                    const auto &caller = p.def(parent.def);
                    auto site = p.at(caller, parent.pc);
                    if (site.op == Call) {
                        parent.values[site.dst] = result;
                        parent.pc = p.start(caller, site.next);
                        break;
                    }
                    if (!parent.yes) {
                        parent.yes = result;
                        auto &child = frames[++depth];
                        child = parent;
                        child.pc = p.start(caller, site.next);
                        break;
                    }
                    result = choice(parent.test, parent.yes, result);
                    if (!result) return 0;
                }
            } else {
                U x = read(f, s.src[0]);
                U result = s.op == Copy ? x : binary(s.op, x, read(f, s.src[1]));
                if (!result) return 0;
                f.values[s.dst] = result;
                ++f.pc;
            }
        }
        return 0;
    }

    DEVICE bool immediate(U i) {
        return nodes[i].op == Literal &&
            (nodes[i].value() < 4096 || -nodes[i].value() < 4096);
    }
    DEVICE bool comparison(U i) { return nodes[i].op >= Lt && nodes[i].op <= Ne; }
    DEVICE void mark_cmp(Expr a) {
        reg[a.x] = 1;
        if (nodes[a.y].op != Literal || nodes[a.y].value() >= 4096) reg[a.y] = 1;
    }
    DEVICE U compare(Code &c, U test) {
        Expr a = nodes[test];
        if (!comparison(test)) {
            c.emit(0xf100001f | (reg[test] << 5)); // CMP #0
            return 1; // NE
        }
        U rhs = nodes[a.y].op == Literal && nodes[a.y].value() < 4096
            ? 0xf100001f | (nodes[a.y].x << 10) : 0xeb00001f | (reg[a.y] << 16);
        c.emit(rhs | (reg[a.x] << 5));
        return condition_code(a.op);
    }

    // Reverse reachability then topological emission. Each live expression
    // gets its own caller-saved register, with the result written directly to x0.
    template<U N>
    DEVICE bool emit(Code &c, U root, bool loop, const BodyStorage<N> &b) {
        for (U i = 1; i < count; ++i) reg[i] = 0;
        reg[root] = 1;
        for (U i = root; i; --i) {
            if (!reg[i]) continue;
            auto a = nodes[i];
            if (a.op == Input || a.op == Literal) continue;
            if (comparison(i)) mark_cmp(a);
            else {
                reg[a.x] = 1;
                if (a.op != Shift && (a.op != Add || !immediate(a.y))) reg[a.y] = 1;
                if (a.op == Select) {
                    if (comparison(a.cond)) mark_cmp(nodes[a.cond]);
                    else reg[a.cond] = 1;
                }
            }
        }
        if (loop) c.emit(0xb4000001); // CBZ x1, exit
        U temp = 2;
        for (U i = 1; i <= root; ++i) {
            if (!reg[i]) continue;
            auto a = nodes[i];
            if (a.op == Input) {
                reg[i] = a.x;
                if (i == root && a.x) c.mov(0, a.x);
                continue;
            }
            U rd = reg[i] = i == root ? 0 : temp++;
            if (rd > 15) return false;
            if (a.op == Literal) {
                c.load(rd, {1, a.x, a.y}, b);
            } else if (a.op == Shift) {
                // LSL #k aliases UBFM #(64-k), #(63-k).
                c.emit(0xd3400000 | ((64 - a.y) << 16) | ((63 - a.y) << 10) | (reg[a.x] << 5) | rd);
            } else if (a.op == Add && immediate(a.y)) {
                Wide n = nodes[a.y].value();
                U opcode = n < 4096 ? 0x91000000 : 0xd1000000;
                c.emit(opcode | (U(n < 4096 ? n : -n) << 10) | (reg[a.x] << 5) | rd);
            } else if (a.op == Select) {
                U condition = compare(c, a.cond);
                c.emit(0x9a800000 | (reg[a.y] << 16) | (condition << 12) | (reg[a.x] << 5) | rd);
            } else if (comparison(i)) {
                U condition = compare(c, i);
                c.emit(0x9a9f07e0 | ((condition ^ 1) << 12) | rd); // CSET
            } else {
                U opcode = a.op == Add ? 0x8b000000 : 0xcb000000;
                c.emit(opcode | (reg[a.y] << 16) | (reg[a.x] << 5) | rd);
            }
        }
        if (loop) {
            c.emit(0xf1000421); // SUBS x1, x1, #1
            c.emit(0x54000001 | (((1 - c.count) & 0x7ffff) << 5)); // B.NE body
            c.words[0] |= c.count << 5;
        }
        c.emit(0xd65f03c0);
        return c.count <= c.limit;
    }
};
