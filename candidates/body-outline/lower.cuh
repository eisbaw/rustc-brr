// Statement lowering: parses one statement, checks types and borrows, and emits
// 64-bit operations. Runs twice per statement, first to count and then to emit.
#pragma once
#include "front.cuh"

struct Val {
    u32 lo, hi;
    u64 imm;
    u8 ty;    // BadTy while a literal has no type yet
};

constexpr u32 MaxDepth = 96, MaxLocals = 16, MaxArgs = 6, MaxReads = 24;

struct Inline {
    u32 names[MaxLocals];
    Val vals[MaxLocals];
    u32 n;
};

template <bool Emit> struct Lower {
    const View &v;
    Fn &f;
    u32 fn, at, n;             // at: first operation, n: emitted so far
    u32 bad = 0;
    Inline *in = nullptr;      // set while expanding a helper body
    u32 reads[MaxReads], nreads = 0;
    bool calling = false;

    HD Lower(const View &v, u32 fn, u32 at) : v(v), f(v.fn[fn]), fn(fn), at(at), n(0) {}

    HD bool fail(u32 why) {
        if (!bad)
            bad = why;
        return false;
    }
    HD u32 put(u8 code, u8 flags, u8 aux, u8 ty, u32 a, u32 b = Zero, u32 c = Zero, u64 imm = 0) {
        u32 id = at + n++;
        if (Emit)
            v.op[id] = Op{code, flags, aux, ty, a, b, c, imm};
        return 2 * id;
    }
    HD static bool fits(u64 x, u8 ty) {
        u32 w = width(ty) - (is_signed(ty) ? 1 : 0);
        return w >= 64 || !(x >> w);
    }
    HD bool give(Val &x, u8 ty) {  // assign a type to a literal, or check it
        if (x.ty == BadTy) {
            if (!fits(x.imm, ty))
                return fail(Literal);
            x.ty = ty;
            x.lo = x.imm ? put(Const, 0, 0, ty, Zero, Zero, Zero, x.imm) : Zero;
            x.hi = Zero;
            return true;
        }
        return x.ty == ty || fail(Types);
    }
    HD u32 canonical(u32 r, u8 ty) {  // after a 32-bit form
        u32 w = width(ty);
        return w == 32 && !is_signed(ty) ? r : put(is_signed(ty) ? Sxt : Uxt, 0, (u8)w, ty, r);
    }
    HD bool cast(Val &x, u8 to) {
        if (x.ty == BadTy)
            return give(x, to);
        u8 from = x.ty;
        u32 wf = width(from), wt = width(to);
        x.ty = to;
        if (from == to)
            return true;
        if (wt == 128) {
            if (wf != 128)
                x.hi = is_signed(from) ? put(Asr, 0, 63, I64, x.lo) : Zero;
            return true;
        }
        x.hi = Zero;
        if (wt == 64 || (wf < wt && (!is_signed(from) || is_signed(to))) || (wf == wt && is_signed(from) == is_signed(to)))
            return true;
        x.lo = put(is_signed(to) ? Sxt : Uxt, 0, (u8)wt, to, x.lo);
        return true;
    }
    HD bool invert(Val &x) {
        if (x.ty == BadTy)
            return fail(Literal);
        u32 w = width(x.ty);
        if (w == 128 || w == 64 || is_signed(x.ty)) {
            x.lo = put(Not, 0, 0, x.ty, x.lo);
            if (w == 128)
                x.hi = put(Not, 0, 0, x.ty, x.hi);
        } else
            x.lo = canonical(put(Not, W, 0, x.ty, x.lo), x.ty);
        return true;
    }
    HD bool shift(Val &x, u64 by, bool left) {
        if (x.ty == BadTy)
            return fail(Literal);
        u32 w = width(x.ty);
        if (by >= w)
            return fail(Overflow);
        u8 k = (u8)by;
        if (!k)
            return true;
        bool s = is_signed(x.ty);
        if (w == 128) {
            u32 lo = x.lo, hi = x.hi;
            if (left) {
                x.hi = k < 64 ? put(Extr, 0, 64 - k, U64, hi, lo) : k == 64 ? lo : put(Shl, 0, k - 64, U64, lo);
                x.lo = k < 64 ? put(Shl, 0, k, U64, lo) : Zero;
            } else {
                x.lo = k < 64 ? put(Extr, 0, k, U64, hi, lo) : k == 64 ? hi : put(s ? Asr : Shr, 0, k - 64, U64, hi);
                x.hi = k < 64 ? put(s ? Asr : Shr, 0, k, U64, hi) : s ? put(Asr, 0, 63, U64, hi) : Zero;
            }
        } else if (left)
            x.lo = w == 64 ? put(Shl, 0, k, x.ty, x.lo) : canonical(put(Shl, W, k, x.ty, x.lo), x.ty);
        else
            x.lo = put(s ? Asr : Shr, 0, k, x.ty, x.lo);
        return true;
    }
    HD bool binary(Val &x, u8 op, Val &y) {
        if (op == '<' || op == '>') {
            if (y.ty != BadTy)
                return fail(Types);
            return shift(x, y.imm, op == '<');
        }
        if (x.ty == BadTy && y.ty == BadTy)
            return fail(Literal);
        if (!(x.ty == BadTy ? give(x, y.ty) : give(y, x.ty)))
            return false;
        u8 ty = x.ty, lint = in ? 0 : Lint;
        u32 w = width(ty);
        if (op == '&' || op == '|' || op == '^') {
            u8 c = op == '&' ? And : op == '|' ? Orr : Eor;
            x.lo = put(c, 0, 0, ty, x.lo, y.lo);
            if (w == 128)
                x.hi = put(c, 0, 0, ty, x.hi, y.hi);
            return true;
        }
        if (w == 128) {
            if (op == '+' || op == '-') {
                u8 c = op == '+' ? AddC : SubB;
                u32 lo = put(c, lint, 0, U64, x.lo, y.lo, Zero);
                x.hi = put(c, 0, 0, U64, x.hi, y.hi, lo + 1);
                x.lo = lo;
            } else {
                u32 lo = put(Mul, lint, 0, U64, x.lo, y.lo), hi = put(UMulH, 0, 0, U64, x.lo, y.lo);
                if (x.hi != Zero)
                    hi = put(Add, 0, 0, U64, hi, put(Mul, 0, 0, U64, x.hi, y.lo));
                if (y.hi != Zero)
                    hi = put(Add, 0, 0, U64, hi, put(Mul, 0, 0, U64, y.hi, x.lo));
                x.lo = lo;
                x.hi = hi;
            }
            return true;
        }
        u8 c = op == '+' ? Add : op == '-' ? Sub : Mul;
        x.lo = w == 64 ? put(c, lint, 0, ty, x.lo, y.lo) : canonical(put(c, W | lint, 0, ty, x.lo, y.lo), ty);
        return true;
    }

    HD bool note_read(u32 var) {
        if (calling) {  // compared with the variables the call borrows mutably
            if (nreads == MaxReads)
                return fail(Capacity);
            reads[nreads++] = var;
        }
        if (Emit)
            fetch_add(&v.var[var].uses, 1);
        return true;
    }

    // One leaf: literal, variable, by-value parameter or constant index of a borrowed array.
    HD bool leaf(u32 &t, Val &x) {
        u8 k = kind(v, t);
        x = Val{Zero, Zero, 0, BadTy};
        if (k == '0') {
            if (!number(v, t, x.imm))
                return fail(Literal);
            ++t;
            return true;
        }
        if (k == '*') {
            if (in || !is(v, t + 1, "IndexConst") || kind(v, t + 2) != '(' || kind(v, t + 3) != 'a' ||
                kind(v, t + 4) != ')' || kind(v, t + 5) != '.' || !is(v, t + 6, "index") || kind(v, t + 7) != '(' ||
                kind(v, t + 9) != ')')
                return fail(Syntax);
            u32 var = find_var(v, fn, t + 3);
            u64 i;
            if (var == None || var < v.bounds)
                return fail(Unknown);
            const Param &p = f.param[(var - v.bounds) % MaxParams];
            if (p.kind != RefArray)
                return fail(Types);
            if (!number(v, t + 8, i) || i >= p.len)
                return fail(Index);
            if (!note_read(var))
                return false;
            x.ty = p.ty;
            x.lo = put(Load, 0, (u8)((var - v.bounds) % MaxParams), p.ty, Zero, Zero, Zero, i << (p.ty & 7));
            t += 10;
            return true;
        }
        if (k != 'a')
            return fail(Syntax);
        if (in) {
            for (u32 i = 0; i < in->n; ++i)
                if (same(v, in->names[i], t)) {
                    x = in->vals[i];
                    ++t;
                    return x.ty != BadTy || fail(Order);
                }
            return fail(Unknown);
        }
        u32 var = find_var(v, fn, t);
        if (var == None)
            return fail(Unknown);
        if (!note_read(var))
            return false;
        ++t;
        if (var >= v.bounds) {
            u32 i = (var - v.bounds) % MaxParams;
            const Param &p = f.param[i];
            if (p.kind != ByValue)
                return fail(Types);
            x.ty = p.ty;
            x.lo = put(Arg, 0, (u8)i, p.ty, Zero);
            return true;
        }
        x.ty = v.var[var].ty;
        x.lo = VarTag | var << 1;
        x.hi = width(x.ty) == 128 ? x.lo | 1 : Zero;
        return true;
    }

    // Parses until a token that cannot continue the expression. The caller checks that token.
    HD bool expr(u32 &t, Val &x) {
        struct Frame {
            Val lhs;
            u8 op, not_;  // op 0: no left operand yet
        } s[MaxDepth];
        u32 d = 0;
        s[0].op = s[0].not_ = 0;
        for (;;) {
            // Expect a primary.
            u8 k = kind(v, t);
            if (k == '!') {
                ++s[d].not_;
                ++t;
                continue;
            }
            if (k == '(') {
                if (++d == MaxDepth)
                    return fail(Capacity);
                s[d].op = s[d].not_ = 0;
                ++t;
                continue;
            }
            if (!leaf(t, x))
                return false;
            for (;;) {
                for (; s[d].not_; --s[d].not_)
                    if (!invert(x))
                        return false;
                while (is(v, t, "as")) {
                    u8 ty = scalar(v, f.file, t + 1);
                    if (ty == BadTy)
                        return fail(Types);
                    if (!cast(x, ty))
                        return false;
                    t += 2;
                    if (kind(v, t) == '<')  // parsed by rustc as generic arguments
                        return fail(Syntax);
                }
                k = kind(v, t);
                bool two = (k == '<' || k == '>') && kind(v, t + 1) == k && v.tpos[t + 1] == v.tpos[t] + 1;
                bool op = two || k == '+' || k == '-' || k == '*' || k == '&' || k == '|' || k == '^';
                if (op) {
                    if (s[d].op)
                        return fail(Syntax);  // precedence between two operators is left to rustc
                    s[d].op = k;
                    s[d].lhs = x;
                    t += two ? 2 : 1;
                    break;  // expect the right operand
                }
                if (s[d].op) {
                    Val r = x;
                    x = s[d].lhs;
                    if (!binary(x, s[d].op, r))
                        return false;
                    s[d].op = 0;
                }
                if (!d)
                    return true;
                if (k != ')')
                    return fail(Syntax);
                ++t;
                --d;
            }
        }
    }

    // `* name = expr ;` inside a helper: returns the local index of the output.
    HD bool expand(const Fn &g, const Val *args, Val *outs) {
        Inline env;
        env.n = 0;
        u32 a = 0, o = 0;
        for (u32 p = 0; p < g.params; ++p) {
            env.names[env.n] = g.param[p].name;
            env.vals[env.n] = Val{Zero, Zero, 0, BadTy};
            if (g.param[p].kind == ByValue)
                env.vals[env.n] = args[a++];
            else if (g.param[p].kind != MutScalar)
                return fail(Callee);
            ++env.n;
        }
        if (g.close - g.open > 10)
            return fail(Callee);
        bool done[MaxLocals] = {};
        in = &env;
        for (u32 b = g.open + 1; b < g.close; ++b) {
            u32 t = v.bound[b - 1] + 1, end = v.bound[b];
            Val x;
            if (is(v, t, "let")) {
                if (kind(v, t + 1) != 'a' || is(v, t + 1, "mut") || kind(v, t + 2) != ':' || kind(v, t + 4) != '=')
                    return fail(Callee);
                u8 ty = scalar(v, g.file, t + 3);
                u32 name = t + 1;
                if (ty == BadTy)
                    return fail(Types);
                for (u32 i = 0; i < env.n; ++i)
                    if (same(v, env.names[i], name))
                        return fail(Duplicate);
                t += 5;
                if (!expr(t, x) || !give(x, ty))
                    return false;
                if (env.n == MaxLocals)
                    return fail(Capacity);
                env.names[env.n] = name;
                env.vals[env.n++] = x;
            } else if (kind(v, t) == '*' && kind(v, t + 1) == 'a' && kind(v, t + 2) == '=') {
                u32 p = 0;
                o = 0;
                for (; p < g.params && !same(v, g.param[p].name, t + 1); ++p)
                    o += g.param[p].kind == MutScalar;
                if (p == g.params || g.param[p].kind != MutScalar || done[p])
                    return fail(Callee);
                done[p] = true;
                t += 3;
                if (!expr(t, x) || !give(x, g.param[p].ty))
                    return false;
                outs[o] = x;
            } else
                return fail(Callee);
            if (t != end)
                return fail(Syntax);
        }
        for (u32 p = 0; p < g.params; ++p)
            if (g.param[p].kind == MutScalar && !done[p])
                return fail(Callee);
        in = nullptr;
        return true;
    }

    HD void define(Var &x, Val r) {
        if (r.lo & VarTag && r.lo != Zero)
            r.lo = put(Copy, 0, 0, r.ty, r.lo);
        if (r.hi & VarTag && r.hi != Zero)
            r.hi = put(Copy, 0, 0, r.ty, r.hi);
        if (Emit) {
            x.lo = r.lo;
            x.hi = r.hi;
        }
    }

    HD bool call(u32 t, u32 end) {
        u32 s = find_symbol(v, f.file, t);
        if (s == None || v.item[s].kind != ItemFn || find_var(v, fn, t) != None)
            return fail(Callee);
        const Fn &g = v.fn[v.item[s].fn];
        if (!g.usable || g.params > MaxArgs + 3 || v.item[s].fn == fn)
            return fail(Callee);
        t += 2;
        u32 out[4], outs = 0, nargs = 0;
        Val args[MaxArgs], res[4];
        calling = true;
        for (u32 p = 0; p < g.params; ++p) {
            if (g.param[p].kind == MutScalar) {
                if (kind(v, t) != '&' || !is(v, t + 1, "mut") || kind(v, t + 2) != 'a')
                    return fail(Syntax);
                u32 x = find_var(v, fn, t + 2);
                if (x == None || x >= v.bounds || outs == 4)
                    return fail(Unknown);
                if (!v.var[x].mut_ || x >= cur)
                    return fail(Borrow);
                if (v.var[x].ty != g.param[p].ty)
                    return fail(Types);
                // One writer per variable keeps every value in single assignment form.
                if (Emit && fetch_add(&v.var[x].writes, 1))
                    return fail(Borrow);
                out[outs++] = x;
                t += 3;
            } else if (g.param[p].kind == ByValue) {
                if (nargs == MaxArgs)
                    return fail(Capacity);
                if (!expr(t, args[nargs]) || !give(args[nargs], g.param[p].ty))
                    return false;
                ++nargs;
            } else
                return fail(Callee);
            if (kind(v, t) != (p + 1 == g.params ? ')' : ','))
                return fail(Syntax);
            ++t;
        }
        if (t != end)
            return fail(Syntax);
        for (u32 i = 0; i < outs; ++i)
            for (u32 k = 0; k < nreads; ++k)
                if (out[i] == reads[k])
                    return fail(Borrow);
        for (u32 i = 0; i < outs; ++i)
            res[i] = Val{Zero, Zero, 0, BadTy};
        u8 w = g.helper_wide ? 0 : W, ty = g.helper_wide ? U64 : U32;
        if (g.helper == AddCarry || g.helper == SubBorrow) {
            u32 d = put(g.helper == AddCarry ? AddC : SubB, w, 0, ty, args[1].lo, args[2].lo, args[0].lo);
            res[0] = Val{d, Zero, 0, ty};
            res[1] = Val{d + 1, Zero, 0, U8};
        } else if (g.helper == MulWide) {
            res[0] = Val{put(Mul, 0, 0, U64, args[0].lo, args[1].lo), Zero, 0, U64};
            res[1] = Val{put(UMulH, 0, 0, U64, args[0].lo, args[1].lo), Zero, 0, U64};
        } else if (g.helper == Select) {
            // Folding keeps the conditional select only for a condition known to be 0 or 1.
            u32 m = put(Mask, 0, 0, I8, args[0].lo);
            put(Blend, w, 0, ty, m, args[1].lo, args[2].lo);
            res[0] = Val{put(Sel, w, 0, ty, args[0].lo, args[1].lo, args[2].lo), Zero, 0, ty};
        } else if (!expand(g, args, res))
            return false;
        for (u32 i = 0; i < outs; ++i)
            define(v.var[out[i]], res[i]);
        return true;
    }

    u32 cur = 0;
    HD void statement(u32 b) {
        cur = b;
        u32 t = v.bound[b - 1] + 1, end = v.bound[b];
        Val x;
        if (is(v, t, "let")) {
            Var &d = v.var[b];
            t += d.mut_ ? 6 : 5;  // bind_let checked `let [mut] name : type =`
            if (!expr(t, x) || !give(x, d.ty))
                return;
            if (t != end) {
                fail(Syntax);
                return;
            }
            if (!d.mut_)
                define(d, x);
            return;
        }
        if (kind(v, t) == 'a' && kind(v, t + 1) == '(') {
            call(t, end);
            return;
        }
        if (kind(v, t) != '*') {
            fail(Syntax);
            return;
        }
        u32 name, index = 0;
        bool array = is(v, t + 1, "IndexConst");
        if (array) {
            u64 i;
            if (kind(v, t + 2) != '(' || kind(v, t + 3) != '&' || !is(v, t + 4, "mut") || kind(v, t + 5) != 'a' ||
                kind(v, t + 6) != ')' || kind(v, t + 7) != '.' || !is(v, t + 8, "index_mut") || kind(v, t + 9) != '(' ||
                !number(v, t + 10, i) || kind(v, t + 11) != ')' || kind(v, t + 12) != '=' || i >= MaxElems) {
                fail(Syntax);
                return;
            }
            name = t + 5;
            index = (u32)i;
            t += 13;
        } else {
            if (kind(v, t + 1) != 'a' || kind(v, t + 2) != '=') {
                fail(Syntax);
                return;
            }
            name = t + 1;
            t += 3;
        }
        u32 var = find_var(v, fn, name);
        if (var == None || var < v.bounds) {
            fail(Unknown);
            return;
        }
        u32 pi = (var - v.bounds) % MaxParams;
        const Param &p = f.param[pi];
        if (p.kind != (array ? MutArray : MutScalar)) {
            fail(Types);
            return;
        }
        if (array && index >= p.len) {
            fail(Index);
            return;
        }
        if (Emit)
            fetch_add(&v.var[var].uses, 1);
        if (!expr(t, x) || !give(x, p.ty))
            return;
        if (t != end) {
            fail(Syntax);
            return;
        }
        put(Store, 0, (u8)pi, p.ty, x.lo, Zero, Zero, (u64)index << (p.ty & 7));
    }
};

HD inline void count_ops(const View &v, u32 b) {
    v.op_count[b] = 0;
    u32 fn = v.owner[b];
    if (fn == None || v.fn[fn].bad)
        return;
    Lower<false> l(v, fn, 0);
    l.statement(b);
    if (l.bad)
        return reject(v.fn[fn], l.bad);
    v.op_count[b] = l.n;
}
HD inline void emit_ops(const View &v, u32 b) {
    u32 fn = v.owner[b];
    if (fn == None || v.fn[fn].bad)
        return;  // leftover slots belong to a rejected function and are never read
    Lower<true> l(v, fn, v.op_offset[b]);
    l.statement(b);
    if (l.bad || l.n != v.op_count[b])
        reject(v.fn[fn], l.bad ? l.bad : (u32)Capacity);
}
