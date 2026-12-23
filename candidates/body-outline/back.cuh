// Per-function passes over straight-line operations: fold, liveness, then
// register allocation and AArch64 encoding in one forward walk.
#pragma once
#include "lower.cuh"

struct Link {
    u32 next[3];   // next use of each operand after this operation, 0 if none
    u32 param[3];  // next use of the parameter behind a load operand
    u32 def[2];    // first use of each result
};

// Adjacent bytes of a borrowed array, assembled little endian and shifted.
struct Run {
    u8 param, count, at, shift;  // count 0: none
};
HDI u32 pack(Run r) { return r.param | (u32)r.count << 8 | (u32)r.at << 16 | (u32)r.shift << 24; }
HDI Run unpack(u32 x) { return {(u8)x, (u8)(x >> 8), (u8)(x >> 16), (u8)(x >> 24)}; }

struct Back {
    u32 *repl;      // per value: replacement during folding, then spill slot
    u8 *bits;       // per value: upper bound on significant bits, then use count
    u32 *run, *rest;  // per operation: value = rest + adjacent parameter bytes << shift
    u32 *next;      // per value: next use
    u8 *reg;        // per value: register or NoReg
    Link *link;     // per operation
    u32 *code;      // CodePerOp words per operation plus CodeSlack per function
    u32 *loads;     // per function and array element: first load
    u32 *final_offset;
    u32 *text;
};
constexpr u32 CodePerOp = 6, CodeSlack = 96;
constexpr u8 NoReg = 0xff;
constexpr u32 ParamRef = 0x40000000u;
constexpr u32 SaveArea = 96;

HDI bool is_const(const View &v, u32 r, u64 &x) {
    if (r == Zero) {
        x = 0;
        return true;
    }
    if (r & 1 || v.op[r >> 1].code != Const)
        return false;
    x = v.op[r >> 1].imm;
    return true;
}
HDI u64 low(u32 n) { return n >= 64 ? ~0ull : (1ull << n) - 1; }

// ---------------------------------------------------------------- folding

HD inline void merge_stores(const View &v, Fn &f, u32 *slots, u32 repeated);
HD inline u32 fold(const View &v, const Back &k, Fn &f, u32 *loads) {
    u32 scalars[MaxParams];
    for (u32 i = 0; i < MaxParams * MaxElems; ++i)
        loads[i] = None;
    for (u32 i = 0; i < MaxParams; ++i)
        scalars[i] = None;
    u32 why = 0, mask_of = None, mask = None, repeated = 0;
    for (u32 i = f.ops; i < f.ops_end; ++i) {
        Op &o = v.op[i];
        u32 d0 = 2 * i, d1 = d0 + 1;
        u32 r[3] = {o.a, o.b, o.c}, b[3];
        for (u32 j = 0; j < 3; ++j) {
            u32 x = r[j];
            if (x & VarTag && x != Zero) {
                const Var &w = v.var[(x & ~VarTag) >> 1];
                x = x & 1 ? w.hi : w.lo;
                if (x == None)
                    return Order;
            }
            if (x != Zero) {
                if (x >= d0)
                    return Order;  // used before its definition
                x = k.repl[x];
            }
            r[j] = x;
            b[j] = x == Zero ? 0 : k.bits[x];
        }
        u64 ca = 0, cb = 0;
        bool ka = is_const(v, r[0], ca), kb = is_const(v, r[1], cb);
        u32 w = o.flags & W ? 32 : 64;
        // Results default to themselves.
        u32 v0 = d0, v1 = d1, n0 = 64, n1 = 0;
        bool constant = false;
        u64 value = 0;
        Run run{};
        u32 rest = Zero;
        auto swap = [&] {
            u32 t = r[0]; r[0] = r[1]; r[1] = t;
            t = b[0]; b[0] = b[1]; b[1] = t;
            u64 c = ca; ca = cb; cb = c;
            bool q = ka; ka = kb; kb = q;
        };
        if (ka && kb && o.flags & Lint) {
            // Constant user arithmetic that rustc would reject as overflowing.
            u32 tw = width(o.ty);
            bool s = is_signed(o.ty);
            if (tw != 64 || s || o.code == Mul)
                return Overflow;
            if (o.code == Add || o.code == AddC ? ca + cb < ca : ca < cb)
                return Overflow;
        }
        switch (o.code) {
        case Const:
            constant = true;
            value = o.imm;
            break;
        case Copy:
            v0 = r[0];
            n0 = b[0];
            break;
        case Load: {
            u32 &seen = loads[o.aux * MaxElems + (o.imm >> (o.ty & 7))];
            n0 = width(o.ty);
            run = {o.aux, (u8)(1u << (o.ty & 7)), (u8)o.imm, 0};
            if (seen == None)
                seen = d0;
            v0 = seen;
            break;
        }
        case Arg: {
            u32 &seen = scalars[o.aux];
            n0 = is_signed(o.ty) ? 64 : width(o.ty);
            if (seen == None)
                seen = d0;
            v0 = seen;
            break;
        }
        case Store: {
            u32 &seen = loads[o.aux * MaxElems + (o.imm >> (o.ty & 7))];
            if (seen != None)
                repeated |= 1u << o.aux;
            seen = i;
            break;
        }
        case Add:
            if (ka)
                swap();
            if (ka && kb)
                constant = true, value = (ca + cb) & low(w);
            else if (r[1] == Zero && b[0] <= w)
                v0 = r[0], n0 = b[0];
            else {
                n0 = (b[0] > b[1] ? b[0] : b[1]) + 1;
                n0 = n0 > w ? w : n0;
                // Collect sums of shifted neighbouring bytes, whatever else is added in between.
                Run p[2] = {};
                u32 q[2] = {Zero, Zero};
                for (u32 j = 0; j < 2; ++j)
                    if (r[j] != Zero && !(r[j] & 1)) {
                        p[j] = unpack(k.run[r[j] >> 1]);
                        q[j] = k.rest[r[j] >> 1];
                    }
                for (u32 j = 0; j < 2 && !run.count; ++j) {
                    Run lo = p[j], hi = p[1 - j];
                    if (!lo.count || !hi.count || lo.param != hi.param || (q[0] != Zero && q[1] != Zero) ||
                        lo.at + lo.count != hi.at || lo.shift + 8 * lo.count != hi.shift || lo.count + hi.count > 8)
                        continue;
                    run = {lo.param, (u8)(lo.count + hi.count), lo.at, lo.shift};
                    rest = q[0] != Zero ? q[0] : q[1];
                    const Param &from = f.param[lo.param];
                    u32 length = (u32)from.len << (from.ty & 7);
                    bool power = !(run.count & (run.count - 1));
                    if (power && !run.shift && rest == Zero && run.at < 248) {
                        o.code = Load;
                        o.flags = 0;
                        o.aux = run.param;
                        o.ty = run.count == 8 ? U64 : run.count == 4 ? U32 : U16;
                        o.imm = run.at;
                    } else if (run.at < 248 && (power || run.at + 8u <= length || run.at + run.count >= 8)) {
                        o.code = Gather;
                        o.aux = run.param;
                        o.imm = pack(run);
                        r[0] = rest;
                        r[1] = Zero;
                    }
                }
                for (u32 j = 0; j < 2 && !run.count; ++j)
                    if (p[j].count && q[j] == Zero) {
                        run = p[j];
                        rest = r[1 - j];
                    }
            }
            break;
        case Sub:
            if (ka && kb)
                constant = true, value = (ca - cb) & low(w);
            else if (r[1] == Zero && b[0] <= w)
                v0 = r[0], n0 = b[0];
            else
                n0 = w;
            break;
        case Mul:
            if (ka)
                swap();
            if (ka && kb)
                constant = true, value = (ca * cb) & low(w);
            else if (r[1] == Zero)
                constant = true;
            else if (kb && !(cb & (cb - 1))) {
                o.code = Shl;
                o.aux = (u8)ctz64(cb);
                r[1] = Zero;
                n0 = b[0] + o.aux > w ? w : b[0] + o.aux;
                if (!o.aux && b[0] <= w)
                    v0 = r[0], n0 = b[0];
            } else {
                n0 = b[0] + b[1] > w ? w : b[0] + b[1];
                if (w == 64 && b[0] <= 32 && b[1] <= 32)
                    o.flags |= Narrow;
            }
            break;
        case UMulH:
            if (ka)
                swap();
            if (b[0] + b[1] <= 64)
                constant = true;
            else if (ka && kb)
                constant = true, value = mulhi(ca, cb);
            else
                n0 = b[0] + b[1] - 64;
            break;
        case And:
            if (ka)
                swap();
            if (ka && kb)
                constant = true, value = ca & cb;
            else if (r[1] == Zero)
                constant = true;
            else if (kb && (cb & low(b[0])) == low(b[0]))
                v0 = r[0], n0 = b[0];
            else if (kb && !(cb & (cb + 1))) {
                o.code = Uxt;
                o.aux = n0 = (u8)(64 - clz64(cb));
                r[1] = Zero;
            } else {
                u32 kn = kb ? 64 - clz64(cb) : b[1];
                n0 = b[0] < kn ? b[0] : kn;
            }
            break;
        case Orr:
        case Eor:
            if (ka)
                swap();
            if (ka && kb)
                constant = true, value = o.code == Orr ? ca | cb : ca ^ cb;
            else if (r[1] == Zero)
                v0 = r[0], n0 = b[0];
            else
                n0 = b[0] > b[1] ? b[0] : b[1];
            break;
        case Not:
            if (ka)
                constant = true, value = ~ca & low(w);
            else
                n0 = w;
            break;
        case Shl:
            if (ka)
                constant = true, value = (ca << o.aux) & low(w);
            else {
                n0 = b[0] + o.aux > w ? w : b[0] + o.aux;
                if (r[0] != Zero && !(r[0] & 1) && k.rest[r[0] >> 1] == Zero) {
                    run = unpack(k.run[r[0] >> 1]);
                    run.shift += o.aux;
                    if (run.shift >= w)
                        run.count = 0;
                }
            }
            break;
        case Asr:
            if (ka)
                constant = true, value = (u64)((i64)ca >> o.aux);
            else if (b[0] < 64)
                goto logical;
            break;
        case Shr:
        logical:
            o.code = Shr;
            if (ka)
                constant = true, value = ca >> o.aux;
            else if (o.aux >= b[0])
                constant = true;
            else {
                n0 = b[0] - o.aux;
                if (!(r[0] & 1) && v.op[r[0] >> 1].code == Shr) {
                    o.aux += v.op[r[0] >> 1].aux;  // stays below 64 because bits remain
                    r[0] = v.op[r[0] >> 1].a;
                }
            }
            break;
        case Extr:  // (a:b) >> aux, 0 < aux < 64
            if (ka && kb)
                constant = true, value = cb >> o.aux | ca << (64 - o.aux);
            else if (r[0] == Zero) {
                o.code = Shr;
                r[0] = r[1];
                r[1] = Zero;
                if (o.aux >= b[1])
                    constant = true;
                else
                    n0 = b[1] - o.aux;
            } else if (r[1] == Zero) {
                o.code = Shl;
                o.aux = 64 - o.aux;
                n0 = b[0] + o.aux > 64 ? 64 : b[0] + o.aux;
            } else
                n0 = b[0] + 64 - o.aux > 64 ? 64 : b[0] + 64 - o.aux;
            break;
        case Uxt:
            if (ka)
                constant = true, value = ca & low(o.aux);
            else if (b[0] <= o.aux)
                v0 = r[0], n0 = b[0];
            else
                n0 = o.aux;
            break;
        case Sxt:
            if (ka)
                constant = true, value = (u64)((i64)(ca << (64 - o.aux)) >> (64 - o.aux));
            else if (b[0] < o.aux)
                v0 = r[0], n0 = b[0];
            break;
        case AddC: {
            if (b[2] > 1)
                return CarryRange;
            if (ka)
                swap();
            u32 m = (b[0] > b[1] ? b[0] : b[1]) + 1;
            n0 = m > w ? w : m;
            n1 = 1;
            if (ka && kb && r[2] == Zero) {
                u64 s = (ca + cb) & low(w);
                constant = true;
                value = s;
                bool c = w == 32 ? (ca + cb) >> 32 : s < ca;
                if (c)
                    return CarryRange;  // never produced by accepted sources, leave it to rustc
                v1 = Zero;
            } else if (r[1] == Zero && r[2] == Zero)
                v0 = r[0], n0 = b[0], v1 = Zero;
            else if (r[0] == Zero && r[1] == Zero)
                v0 = r[2], n0 = b[2], v1 = Zero;
            else if (m <= w) {
                v1 = Zero;
                if (r[2] == Zero)
                    o.code = Add;
            }
            break;
        }
        case SubB:
            if (b[2] > 1)
                return CarryRange;
            n0 = w;
            n1 = 1;
            if (r[1] == Zero && r[2] == Zero)
                v0 = r[0], n0 = b[0], v1 = Zero;
            break;
        case Sel:
            n0 = b[1] > b[2] ? b[1] : b[2];
            if (b[0] > 1) {
                v0 = k.repl[d0 - 2];  // the blend emitted just before
                n0 = v0 == Zero ? 0 : k.bits[v0];
            } else if (ka)
                v0 = ca ? r[2] : r[1], n0 = ca ? b[2] : b[1];
            else if (r[1] == r[2])
                v0 = r[1];
            break;
        case Mask:
            if (ka)
                constant = true, value = (u64)(i64)(signed char)(u8)(0 - ca);
            else if (r[0] == mask_of)
                v0 = mask;
            else
                mask_of = r[0], mask = d0;
            break;
        case Blend:
            n0 = b[1] > b[2] ? b[1] : b[2];
            if (r[1] == r[2] || r[0] == Zero)
                v0 = r[1], n0 = b[1];
            else if (ka && !~ca)
                v0 = r[2], n0 = b[2];
            break;
        default:
            return Syntax;
        }
        if (constant) {
            o.code = Const;
            o.imm = value;
            v0 = value ? d0 : Zero;
            n0 = 64 - clz64(value);
        }
        // Consumers that read only low bits skip the extension in front of them.
        auto narrow = [&](u32 x, u32 n) {
            while (x != Zero && !(x & 1) && v.op[x >> 1].code == Uxt && v.op[x >> 1].aux >= n)
                x = v.op[x >> 1].a;
            return x;
        };
        u32 reads = o.code == Store ? width(o.ty) : o.code == Uxt || o.code == Sxt ? o.aux : o.flags & (W | Narrow) ? 32 : 64;
        if (reads < 64 && o.code != Shr && o.code != Asr) {
            if (o.code != Sel && o.code != Blend)
                r[0] = narrow(r[0], reads);
            if (o.code != Store && o.code != Uxt && o.code != Sxt) {
                r[1] = narrow(r[1], reads);
                if (o.code == Sel || o.code == Blend)
                    r[2] = narrow(r[2], reads);
            }
        }
        o.a = r[0];
        o.b = r[1];
        o.c = r[2];
        if (o.code == Const || o.code == Load || o.code == Arg)
            o.a = o.b = o.c = Zero;
        k.repl[d0] = v0;
        k.repl[d1] = v1;
        k.bits[d0] = (u8)n0;
        k.bits[d1] = (u8)n1;
        k.run[i] = pack(run);
        k.rest[i] = rest;
    }
    merge_stores(v, f, loads, repeated);
    return why;
}

// Turn stores of neighbouring pieces of one value, of neighbouring loads, or of
// constants into wide stores. Outputs are exclusive borrows, so their order is free.
HD inline void merge_stores(const View &v, Fn &f, u32 *slots, u32 repeated) {
    for (u32 p = 0; p < f.params; ++p) {
        const Param &to = f.param[p];
        if (to.kind != MutArray || repeated >> p & 1)
            continue;
        const u32 *at = slots + p * MaxElems;
        u32 z = 1u << (to.ty & 7), len = to.len;
        if (z == 8 || z * len > 248)
            continue;
        auto piece = [&](u32 i, u32 &base, u32 &shift) {
            base = v.op[at[i]].a;
            shift = 0;
            if (base != Zero && !(base & 1) && v.op[base >> 1].code == Shr) {
                shift = v.op[base >> 1].aux;
                base = v.op[base >> 1].a;
            }
        };
        for (u32 i = 0, step; i < len; i += step) {
            step = 1;
            if (at[i] == None)
                continue;
            u32 base, shift, n = 1, b, s;
            piece(i, base, shift);
            for (; i + n < len && n * z < 8 && at[i + n] != None; ++n) {
                piece(i + n, b, s);
                if (b != base || s != shift + 8 * z * n || base == Zero)
                    break;
            }
            Op &first = v.op[at[i]];
            if (n > 1) {
                u32 bytes = n * z;
                // A wider store may spill into elements that are written later anyway.
                if (bytes & (bytes - 1)) {
                    u32 wide = bytes < 4 ? 4 : 8;
                    bool covered = i * z + wide <= len * z;
                    for (u32 j = i + n; covered && j < i + wide / z; ++j)
                        covered = at[j] != None && at[j] > at[i];
                    if (covered)
                        bytes = wide;
                    else
                        while (bytes & (bytes - 1))
                            bytes &= bytes - 1;
                }
                step = bytes / z < n ? bytes / z : n;
                bool ordered = true;
                for (u32 j = 1; j < step; ++j)
                    ordered &= at[i + j] > at[i];
                if (ordered) {
                    first.ty = bytes == 8 ? U64 : bytes == 4 ? U32 : U16;
                    for (u32 j = 1; j < step; ++j) {
                        v.op[at[i + j]].code = Nop;
                        v.op[at[i + j]].a = Zero;
                    }
                } else
                    step = 1;
                continue;
            }
            if (z != 4 || i + 1 >= len || at[i + 1] == None || at[i + 1] < at[i])
                continue;
            Op &second = v.op[at[i + 1]];
            u64 x, y;
            bool constants = is_const(v, first.a, x) && is_const(v, second.a, y);
            auto loaded = [&](u32 r) { return r != Zero && !(r & 1) && v.op[r >> 1].code == Load && v.op[r >> 1].ty == U32; };
            bool copy = !constants && loaded(first.a) && loaded(second.a) && v.op[first.a >> 1].aux == v.op[second.a >> 1].aux &&
                        v.op[first.a >> 1].imm + 4 == v.op[second.a >> 1].imm && v.op[first.a >> 1].imm < 248;
            if (!constants && !copy)
                continue;
            step = 2;
            u64 where = first.imm;
            if (constants) {
                u64 c = x | y << 32;
                second.a = c ? 2 * at[i] : Zero;
                first = Op{(u8)(c ? Const : Nop), 0, 0, U64, Zero, Zero, Zero, c};
            } else {
                Op l = v.op[first.a >> 1];
                l.ty = U64;
                second.a = 2 * at[i];
                first = l;
            }
            second.ty = U64;
            second.imm = where;
        }
    }
}

// ---------------------------------------------------------------- liveness

// Position p of operation i is i - f.ops + 1. Zero means no further use.
HD inline void liveness(const View &v, const Back &k, Fn &f, u32 *param_next) {
    for (u32 i = 2 * f.ops; i < 2 * f.ops_end; ++i) {
        k.next[i] = 0;
        k.reg[i] = NoReg;
    }
    for (u32 p = 0; p < MaxParams; ++p)
        param_next[p] = 0;
    u8 *uses = k.bits;
    for (u32 i = 2 * f.ops; i < 2 * f.ops_end; ++i)
        uses[i] = 0;
    for (u32 i = f.ops_end; i-- > f.ops;) {
        const Op &o = v.op[i];
        if (o.code == Nop || (o.code != Store && !uses[2 * i] && !uses[2 * i + 1]))
            continue;
        u32 r[3] = {o.a, o.b, o.c};
        for (u32 j = 0; j < 3; ++j)
            if (r[j] != Zero && uses[r[j]] < 2)
                ++uses[r[j]];
    }
    // An operand that nothing else reads can move into the instruction that reads it.
    auto single = [&](u32 r) -> const Op * { return r != Zero && !(r & 1) && uses[r] == 1 ? &v.op[r >> 1] : nullptr; };
    auto fuse = [&](Op &o) {
        bool w = o.flags & W;
        if (o.code == Add)
            for (u32 j = 0; j < 2; ++j) {
                const Op *m = single(j ? o.a : o.b);
                if (!m || m->code != Mul || (m->flags & W && !w))
                    continue;
                o.c = j ? o.b : o.a;
                o.a = m->a;
                o.b = m->b;
                o.flags = w ? W : m->flags & Narrow;
                o.code = MAdd;
                return;
            }
        if (o.code == Add || o.code == And || o.code == Orr || o.code == Eor || o.code == Sub) {
            o.imm = 0;
            for (u32 j = 0; j < (o.code == Sub ? 1u : 2u); ++j) {
                const Op *m = single(j ? o.a : o.b);
                if (!m || !(m->code == Shl || (!w && (m->code == Shr || m->code == Asr))) || (w ? m->aux > 31 : m->flags & W))
                    continue;
                u32 other = j ? o.b : o.a;
                u64 c;
                if (is_const(v, other, c))
                    continue;
                o.a = other;
                o.b = m->a;
                o.imm = (u64)(m->code == Shl ? 0 : m->code == Shr ? 1 : 2) << 22 | (u64)m->aux << 10;
                return;
            }
        }
        if (o.code == Uxt) {
            const Op *m = single(o.a);
            o.imm = 0;
            if (m && m->code == Shr && m->aux + o.aux <= 64) {
                o.imm = m->aux;
                o.a = m->a;
            }
        }
    };
    for (u32 i = f.ops_end; i-- > f.ops;) {
        Op &o = v.op[i];
        Link &l = k.link[i];
        u32 pos = i - f.ops + 1;
        l.def[0] = k.next[2 * i];
        l.def[1] = k.next[2 * i + 1];
        if (o.code != Store && !l.def[0] && !l.def[1]) {
            o.code = Nop;
            continue;
        }
        fuse(o);
        u32 r[3] = {o.a, o.b, o.c};
        for (u32 j = 0; j < 3; ++j) {
            l.next[j] = r[j] == Zero ? 0 : k.next[r[j]];
            l.param[j] = 0;
        }
        u32 p[3] = {None, None, None};
        for (u32 j = 0; j < 3; ++j)
            if (r[j] != Zero && v.op[r[j] >> 1].code == Load)
                p[j] = v.op[r[j] >> 1].aux;
        if (o.code == Store || o.code == Arg || o.code == Gather)
            p[2] = o.aux;
        for (u32 j = 0; j < 3; ++j)
            if (p[j] != None)
                l.param[j] = param_next[p[j]];
        for (u32 j = 0; j < 3; ++j) {
            if (r[j] != Zero)
                k.next[r[j]] = pos;
            if (p[j] != None)
                param_next[p[j]] = pos;
        }
    }
}

// ---------------------------------------------------------------- encoding

HD inline bool logical_immediate(u64 x, u32 &enc) {
    if (!x || !~x)
        return false;
    u32 size = 64;
    while (size > 2) {
        u32 h = size / 2;
        if ((x & low(h)) != (x >> h & low(h)))
            break;
        size = h;
    }
    x &= low(size);
    u32 n, start;
    auto run = [](u64 y) { y >>= ctz64(y); return !(y & (y + 1)); };
    auto count = [](u64 y) { u32 c = 0; for (; y; y &= y - 1) ++c; return c; };
    if (run(x)) {
        n = count(x);
        start = ctz64(x);
    } else {
        u64 y = ~x & low(size);
        if (!run(y))
            return false;
        n = size - count(y);
        start = ctz64(y) + count(y);
    }
    u32 rot = (size - start) % size;
    u32 lg = 63 - clz64(size);
    u32 imms = ((0x3fu << (lg + 1)) | (n - 1)) & 0x3f;
    enc = (size == 64 ? 1u << 22 : 0) | rot << 16 | imms << 10;
    return true;
}

enum Flag : u8 { NoFlag, CarrySet, CarryClear, NotZero };

struct Alloc {
    const View &v;
    const Back &k;
    Fn &f;
    u32 *code, cap, n = 0;
    u32 val[31], next[31];
    u32 used = 0, saved = 0, pin = 0;
    u32 slots = 0, nfree = 0;
    u16 free_[192];
    u32 pnext[MaxParams];
    u8 preg[MaxParams];
    u32 pslot[MaxParams];
    u32 flag = None, flag_next = 0;
    u8 flag_kind = NoFlag;
    u32 patches = 0;
    u32 patch[24];
    u32 bad = 0;

    // x18 is the platform register and x29 the frame pointer.
    static constexpr u32 Usable = 0x5ffbffffu;
    static constexpr u32 Callee = 0x5ff80000u;

    HD Alloc(const View &v, const Back &k, Fn &f, u32 *code, u32 cap) : v(v), k(k), f(f), code(code), cap(cap) {}

    HDI void put(u32 w) {
        if (n < cap)
            code[n] = w;
        ++n;
    }
    // Load or store with a byte offset. Joins the previous instruction into a pair when possible.
    u32 mem_at = None, mem_kind = 0, mem_base = 0, mem_off = 0, mem_reg = 0;
    HD void memory(bool store, u32 lg, u32 base, u32 off, u32 r) {
        u32 size = 1u << lg, kind_ = (u32)store << 2 | lg;
        if (lg >= 2 && mem_at == n - 1 && n && mem_kind == kind_ && mem_base == base && (store || (mem_reg != r && mem_reg != base))) {
            bool up = off == mem_off + size, down = off + size == mem_off;
            u32 low_ = up ? mem_off : off;
            if ((up || down) && !(low_ & (size - 1)) && low_ < 64 * size && n <= cap) {
                u32 x = up ? mem_reg : r, y = up ? r : mem_reg;
                code[n - 1] = 0x29000000u | (lg == 3 ? 0x80000000u : 0) | (store ? 0 : 1u << 22) | (low_ >> lg) << 15 | y << 10 | base << 5 | x;
                mem_at = None;
                return;
            }
        }
        mem_at = n;
        mem_kind = kind_;
        mem_base = base;
        mem_off = off;
        mem_reg = r;
        u32 op = 0x38000000u | lg << 30 | (store ? 0 : 1u << 22) | base << 5 | r;
        put(off & (size - 1) ? op | off << 12 : op | 1u << 24 | (off >> lg) << 10);
    }
    HD u32 slot_take() {
        if (nfree)
            return free_[--nfree];
        if (slots >= 4000)
            bad = Capacity;
        return ++slots;
    }
    HD void slot_give(u32 s) {
        if (nfree < 192)
            free_[nfree++] = (u16)s;
    }
    HDI u32 slot_at(u32 s) const { return SaveArea + 8 * (s - 1); }
    HDI void set(u32 r, u32 x, u32 nx) {
        val[r] = x;
        next[r] = nx;
        used |= 1u << r;
        if (x & ParamRef)
            preg[x & 0xff] = (u8)r;
        else
            k.reg[x] = (u8)r;
    }
    HD void drop(u32 r) {
        u32 x = val[r];
        used &= ~(1u << r);
        if (x & ParamRef)
            preg[x & 0xff] = NoReg;
        else
            k.reg[x] = NoReg;
    }
    HD u32 take() {
        u32 avail = Usable & ~used & ~pin;
        if (avail) {
            // Prefer registers that need no save, then ones already saved.
            u32 a = avail & ~Callee ? avail & ~Callee : avail & saved ? avail & saved : avail;
            u32 r = ctz64(a);
            saved |= Callee & 1u << r;
            return r;
        }
        u32 best = None, far = 0;
        for (u32 m = Usable & ~pin; m; m &= m - 1) {
            u32 r = ctz64(m);
            if (best == None || next[r] > far) {
                best = r;
                far = next[r];
            }
        }
        if (best == None) {
            bad = Capacity;
            return 0;
        }
        u32 x = val[best];
        if (x & ParamRef) {
            u32 p = x & 0xff;
            if (p < 8 && !pslot[p]) {
                pslot[p] = slot_take();
                memory(true, 3, 31, slot_at(pslot[p]), best);
            }
        } else {
            u8 c = x & 1 ? Nop : v.op[x >> 1].code;
            if (c != Const && c != Load && !k.repl[x]) {
                k.repl[x] = slot_take();
                memory(true, 3, 31, slot_at(k.repl[x]), best);
            }
        }
        drop(best);
        return best;
    }
    HD void constant(u32 r, u64 x) {
        u32 e;
        u32 zeros = 0, ones = 0;
        for (u32 h = 0; h < 4; ++h) {
            u16 q = (u16)(x >> 16 * h);
            zeros += !q;
            ones += q == 0xffff;
        }
        if (zeros < 3 && ones < 3 && logical_immediate(x, e)) {
            put(0xb20003e0u | e | r);
            return;
        }
        bool inv = ones > zeros, first = true;
        u16 skip = inv ? 0xffff : 0;
        for (u32 h = 0; h < 4; ++h) {
            u16 q = (u16)(x >> 16 * h);
            if (q == skip && !(h == 3 && first))
                continue;
            if (first)
                put((inv ? 0x92800000u : 0xd2800000u) | h << 21 | (u32)(u16)(inv ? ~q : q) << 5 | r);
            else
                put(0xf2800000u | h << 21 | (u32)q << 5 | r);
            first = false;
        }
    }
    HD u32 param(u32 p) {
        u32 r = preg[p];
        if (r == NoReg) {
            r = take();
            if (p >= 8) {
                if (patches == 24)
                    bad = Capacity;
                else
                    patch[patches++] = n | (p - 8) << 24;
                put(0xf94003e0u | r);
            } else if (pslot[p])
                memory(false, 3, 31, slot_at(pslot[p]), r);
            else
                bad = Capacity;
            set(r, ParamRef | p, pnext[p]);
        }
        pin |= 1u << r;
        return r;
    }
    HD static u32 condition(u8 kind) { return kind == CarrySet ? 2 : kind == CarryClear ? 3 : 1; }
    HD u32 cset(u32 x, u32 nx) {
        u32 r = take();
        put(0x1a9f07e0u | (condition(flag_kind) ^ 1) << 12 | r);
        set(r, x, nx);
        return r;
    }
    // Register holding value x, materializing it if needed. Stays pinned until the operation ends.
    HD u32 reg(u32 x) {
        if (x == Zero)
            return 31;
        u32 r = k.reg[x];
        if (r == NoReg) {
            if (k.repl[x]) {
                r = take();
                memory(false, 3, 31, slot_at(k.repl[x]), r);
                set(r, x, k.next[x]);
            } else if (flag == x)
                r = cset(x, k.next[x]);
            else {
                const Op &o = v.op[x >> 1];
                if (x & 1 || (o.code != Const && o.code != Load)) {
                    bad = Order;
                    return 0;
                }
                if (o.code == Const) {
                    r = take();
                    constant(r, o.imm);
                } else {
                    u32 b = param(o.aux);
                    r = take();
                    memory(false, o.ty & 7, b, (u32)o.imm, r);
                }
                set(r, x, k.next[x]);
            }
        }
        pin |= 1u << r;
        return r;
    }
    // About to overwrite the flags: keep a carry that is needed after operation o.
    HD void clobber(const Op &o, const Link &l) {
        if (flag == None)
            return;
        u32 nx = flag == o.a ? l.next[0] : flag == o.b ? l.next[1] : flag == o.c ? l.next[2] : flag_next;
        if (nx && k.reg[flag] == NoReg && !k.repl[flag])
            pin |= 1u << cset(flag, nx);
        flag = None;
    }
    HD void used_operand(u32 x, u32 nx) {
        if (x == Zero)
            return;
        k.next[x] = nx;
        if (flag == x)
            flag_next = nx;
        u32 r = k.reg[x];
        if (r != NoReg) {
            next[r] = nx;
            if (!nx)
                drop(r);
        }
        if (!nx && k.repl[x]) {
            slot_give(k.repl[x]);
            k.repl[x] = 0;
        }
    }
    HD void used_param(u32 p, u32 nx) {
        pnext[p] = nx;
        u32 r = preg[p];
        if (r != NoReg) {
            next[r] = nx;
            if (!nx)
                drop(r);
        }
    }
};

HD inline u32 allocate(const View &v, const Back &k, Fn &f, const u32 *param_next, u32 *code, u32 cap) {
    Alloc a(v, k, f, code, cap);
    for (u32 i = 2 * f.ops; i < 2 * f.ops_end; ++i)
        k.repl[i] = 0;  // from here on: spill slot
    for (u32 p = 0; p < MaxParams; ++p) {
        a.preg[p] = NoReg;
        a.pslot[p] = 0;
        a.pnext[p] = param_next[p];
        if (p < f.params && p < 8 && param_next[p])
            a.set(p, ParamRef | p, param_next[p]);
    }
    for (u32 i = f.ops; i < f.ops_end; ++i) {
        const Op &o = v.op[i];
        if (o.code == Nop || o.code == Const || o.code == Load)
            continue;
        const Link &l = k.link[i];
        u32 d0 = 2 * i, d1 = d0 + 1;
        u32 sf = o.flags & W ? 0 : 0x80000000u;
        u64 cb = 0;
        a.pin = 0;
        bool imm = is_const(v, o.b, cb) && o.b != Zero;
        bool done = false;
        auto finish_operands = [&] {
            u32 r[3] = {o.a, o.b, o.c};
            for (u32 j = 0; j < 3; ++j) {
                bool again = false;
                for (u32 q = 0; q < j; ++q)
                    again |= r[q] == r[j];
                if (!again)
                    a.used_operand(r[j], l.next[j]);
            }
            for (u32 j = 0; j < 3; ++j) {
                if (r[j] != Zero && v.op[r[j] >> 1].code == Load && !(r[j] & 1))
                    a.used_param(v.op[r[j] >> 1].aux, l.param[j]);
            }
            if (o.code == Store || o.code == Arg || o.code == Gather)
                a.used_param(o.aux, l.param[2]);
            a.pin = 0;
            done = true;
        };
        auto define = [&](u32 id, u32 nx) {
            if (!nx)
                return 31u;
            u32 r = a.take();
            a.set(r, id, nx);
            k.next[id] = nx;
            return r;
        };
        auto one = [&](u32 w) {  // instruction with a single result
            finish_operands();
            a.put(w | define(d0, l.def[0]));
        };
        switch (o.code) {
        case Store: {
            u32 x = a.reg(o.a), b = a.param(o.aux);
            a.memory(true, o.ty & 7, b, (u32)o.imm, x);
            finish_operands();
            break;
        }
        case Arg: {
            u32 x = a.param(o.aux);
            u32 w = width(o.ty);
            if (w == 64) {  // take over the argument register
                finish_operands();
                u32 r = define(d0, l.def[0]);
                if (r != x)
                    a.put(0xaa0003e0u | x << 16 | r);
                break;
            }
            one(is_signed(o.ty) && w < 64 ? 0x93400000u | (w - 1) << 10 | x << 5
                : w == 32 ? 0x2a0003e0u | x << 16
                          : 0x53000000u | (w - 1) << 10 | x << 5);
            break;
        }
        case Add: {
            // A carry still in the flags adds without being materialized.
            u32 x = o.a, y = o.b;
            if (x != Zero && x == a.flag && k.reg[x] == NoReg) {
                x = o.b;
                y = o.a;
            }
            if (y != Zero && y == a.flag && k.reg[y] == NoReg && x != y && !o.imm) {
                u32 rx = a.reg(x);
                u32 inv = Alloc::condition(a.flag_kind) ^ 1;
                one((sf ? 0x9a800400u : 0x1a800400u) | rx << 16 | inv << 12 | rx << 5);
                break;
            }
            u32 rx = a.reg(o.a);
            if (imm && (cb < 4096 || (cb < (1u << 24) && !(cb & 4095)))) {
                one(0x11000000u | sf | (cb < 4096 ? (u32)cb << 10 : 1u << 22 | (u32)(cb >> 12) << 10) | rx << 5);
                break;
            }
            u32 ry = a.reg(o.b);
            one(0x0b000000u | sf | (u32)o.imm | ry << 16 | rx << 5);
            break;
        }
        case MAdd: {
            u32 rx = a.reg(o.a), ry = a.reg(o.b), rc = a.reg(o.c);
            one((o.flags & Narrow ? 0x9ba00000u : 0x1b000000u | sf) | ry << 16 | rc << 10 | rx << 5);
            break;
        }
        case Gather: {
            Run g = unpack((u32)o.imm);
            const Param &from = f.param[o.aux];
            u32 rest = a.reg(o.a), base = a.param(o.aux), t = a.take(), n = g.count, shift = g.shift;
            if (!(n & (n - 1)))
                a.memory(false, ctz64(n), base, g.at, t);
            else if (g.at + 8u <= (u32)from.len << (from.ty & 7)) {
                a.memory(false, 3, base, g.at, t);
                u32 bits = 8 * n < 64 - shift ? 8 * n : 64 - shift;  // insert the low bits at shift, clear the rest
                a.put(0xd3400000u | ((64 - shift) & 63) << 16 | (bits - 1) << 10 | t << 5 | t);
                shift = 0;
            } else {
                a.memory(false, 3, base, g.at + n - 8, t);
                a.put(0xd3400000u | (64 - 8 * n) << 16 | 63u << 10 | t << 5 | t);
            }
            finish_operands();
            a.pin = 1u << t;
            u32 rd = define(d0, l.def[0]);
            a.put(0x0b000000u | sf | (sf || shift < 32 ? shift : 0) << 10 | t << 16 | rest << 5 | rd);
            break;
        }
        case Sub: {
            u32 rx = a.reg(o.a);
            if (imm && cb < 4096 && rx != 31) {
                one(0x51000000u | sf | (u32)cb << 10 | rx << 5);
                break;
            }
            u32 ry = a.reg(o.b);
            one(0x4b000000u | sf | (u32)o.imm | ry << 16 | rx << 5);
            break;
        }
        case Mul: {
            u32 rx = a.reg(o.a), ry = a.reg(o.b);
            one((o.flags & Narrow ? 0x9ba07c00u : 0x1b007c00u | sf) | ry << 16 | rx << 5);
            break;
        }
        case UMulH: {
            u32 rx = a.reg(o.a), ry = a.reg(o.b);
            one(0x9bc07c00u | ry << 16 | rx << 5);
            break;
        }
        case And:
        case Orr:
        case Eor: {
            u32 rx = a.reg(o.a), e;
            u32 op = o.code == And ? 0 : o.code == Orr ? 0x20000000u : 0x40000000u;
            if (imm && logical_immediate(cb, e)) {
                one(0x92000000u | op | e | rx << 5);
                break;
            }
            u32 ry = a.reg(o.b);
            one(0x8a000000u | op | (u32)o.imm | ry << 16 | rx << 5);
            break;
        }
        case Not: {
            u32 rx = a.reg(o.a);
            one(0x2a2003e0u | sf | rx << 16);
            break;
        }
        case Shl: {
            u32 rx = a.reg(o.a), s = o.aux;
            one(sf ? 0xd3400000u | ((64 - s) & 63) << 16 | (63 - s) << 10 | rx << 5
                   : 0x53000000u | ((32 - s) & 31) << 16 | (31 - s) << 10 | rx << 5);
            break;
        }
        case Shr:
        case Asr: {
            u32 rx = a.reg(o.a);
            one((o.code == Shr ? 0xd3400000u : 0x93400000u) | (u32)o.aux << 16 | 63u << 10 | rx << 5);
            break;
        }
        case Extr: {
            u32 rx = a.reg(o.a), ry = a.reg(o.b);
            one(0x93c00000u | ry << 16 | (u32)o.aux << 10 | rx << 5);
            break;
        }
        case Uxt:
        case Sxt: {
            u32 rx = a.reg(o.a);
            one(o.code == Sxt ? 0x93400000u | (u32)(o.aux - 1) << 10 | rx << 5
                : o.aux == 32 && !o.imm ? 0x2a0003e0u | rx << 16
                                        : 0xd3400000u | (u32)o.imm << 16 | (u32)(o.imm + o.aux - 1) << 10 | rx << 5);
            break;
        }
        case AddC:
        case SubB: {
            bool sub = o.code == SubB, carry = l.def[1];
            u8 kind = sub ? CarryClear : CarrySet;
            u32 base = sub ? 0x40000000u : 0;
            bool chain = o.c != Zero && a.flag == o.c && a.flag_kind == kind;
            bool small = imm && o.c == Zero && cb < 4096;
            u32 rx = a.reg(o.a), ry = small ? 0 : a.reg(o.b);
            if (small && rx == 31) {
                small = false;
                ry = a.reg(o.b);
            }
            u32 rc = o.c == Zero || chain ? 31 : a.reg(o.c);
            if (carry) {
                if (!chain && o.c != Zero) {
                    a.clobber(o, l);
                    a.put(sub ? 0xeb0003ffu | rc << 16 : 0xf100041fu | rc << 5);
                } else
                    a.clobber(o, l);
                finish_operands();
                u32 rd = define(d0, l.def[0]);
                if (small)
                    a.put(0x31000000u | base | sf | (u32)cb << 10 | rx << 5 | rd);
                else if (o.c == Zero)
                    a.put(0x2b000000u | base | sf | ry << 16 | rx << 5 | rd);
                else
                    a.put(0x3a000000u | base | sf | ry << 16 | rx << 5 | rd);
                a.flag = d1;
                a.flag_kind = kind;
                a.flag_next = l.def[1];
                k.next[d1] = l.def[1];
            } else if (chain)
                one(0x1a000000u | base | sf | ry << 16 | rx << 5);
            else if (o.c == Zero)
                one(small ? 0x11000000u | base | sf | (u32)cb << 10 | rx << 5 : 0x0b000000u | base | sf | ry << 16 | rx << 5);
            else {
                finish_operands();
                a.pin = rc < 31 ? 1u << rc : 0;
                u32 rd = define(d0, l.def[0]);
                a.put(0x0b000000u | base | sf | ry << 16 | rx << 5 | rd);
                a.put(0x0b000000u | base | sf | rc << 16 | rd << 5 | rd);
            }
            break;
        }
        case Mask: {
            u32 rx = a.reg(o.a);
            finish_operands();
            u32 rd = define(d0, l.def[0]);
            a.put(0x4b0003e0u | rx << 16 | rd);
            a.put(0x93401c00u | rd << 5 | rd);
            break;
        }
        case Blend: {  // b ^ ((b ^ c) & m)
            u32 rm = a.reg(o.a), rx = a.reg(o.b), ry = a.reg(o.c);
            finish_operands();
            a.pin = (rm < 31 ? 1u << rm : 0) | (rx < 31 ? 1u << rx : 0);
            u32 rd = define(d0, l.def[0]);
            a.put(0x4a000000u | sf | ry << 16 | rx << 5 | rd);
            a.put(0x0a000000u | sf | rm << 16 | rd << 5 | rd);
            a.put(0x4a000000u | sf | rx << 16 | rd << 5 | rd);
            break;
        }
        case Sel: {
            u32 rx = a.reg(o.b), ry = a.reg(o.c);
            if (a.flag != o.a) {
                u32 rc = a.reg(o.a);
                a.clobber(o, l);
                a.put(0x7100001fu | rc << 5);
                a.flag = o.a;
                a.flag_kind = NotZero;
                a.flag_next = l.next[0];
            }
            u32 cond = Alloc::condition(a.flag_kind);
            one(0x1a800000u | sf | rx << 16 | cond << 12 | ry << 5);
            break;
        }
        default:
            return Syntax;
        }
        if (!done)
            finish_operands();
        if (a.bad)
            return a.bad;
    }
    if (a.n > cap)
        return Capacity;
    u32 frame = a.slots || a.saved ? (SaveArea + 8 * a.slots + 15) & ~15u : 0;
    if (frame >= 32000)
        return Capacity;
    for (u32 i = 0; i < a.patches; ++i) {
        u32 at = a.patch[i] & 0xffffff, p = a.patch[i] >> 24;
        code[at] |= (frame + 8 * p) / 8 << 10;
    }
    f.words = a.n;
    f.frame = frame;
    f.saved = a.saved;
    return 0;
}

constexpr u32 Prologue = 8;
// Writes the prologue, or the epilogue including the return. Returns the word count.
HD inline u32 edge(const Fn &f, bool enter, u32 *out) {
    u32 n = 0;
    auto adjust = [&] {
        u32 op = enter ? 0xd10003ffu : 0x910003ffu;
        if (f.frame >> 12)
            out[n++] = op | 1u << 22 | (f.frame >> 12) << 10;
        if (f.frame & 4095)
            out[n++] = op | (f.frame & 4095) << 10;
    };
    if (enter && f.frame)
        adjust();
    u32 at = 0, first = 32;
    for (u32 m = f.saved; m; m &= m - 1) {
        u32 r = ctz64(m);
        if (first == 32) {
            first = r;
            continue;
        }
        out[n++] = (enter ? 0xa90003e0u : 0xa94003e0u) | at << 15 | r << 10 | first;
        at += 2;
        first = 32;
    }
    if (first != 32)
        out[n++] = (enter ? 0xf90003e0u : 0xf94003e0u) | at << 10 | first;
    if (!enter) {
        if (f.frame)
            adjust();
        out[n++] = 0xd65f03c0u;
    }
    return n;
}

HD inline u32 *code_of(const Back &k, const Fn &f, u32 fn) { return k.code + (u64)f.ops * CodePerOp + (u64)fn * CodeSlack; }

HD inline void ranges(const View &v, u32 fn) {
    Fn &f = v.fn[fn];
    if (f.bad)
        return;
    // Operations of consecutive statements are contiguous.
    f.ops = v.op_offset[f.open + 1];
    f.ops_end = v.op_offset[f.close - 1] + v.op_count[f.close - 1];
    if (f.close == f.open + 1)
        return reject(f, Syntax);
    if (v.strict) {
        for (u32 b = f.open + 1; b < f.close; ++b) {
            const Var &x = v.var[b];
            if (x.name != None && (x.mut_ ? !x.writes : !x.uses))
                return reject(f, Unused);
        }
        for (u32 p = 0; p < f.params; ++p)
            if (!v.var[v.bounds + fn * MaxParams + p].uses)
                return reject(f, Unused);
    }
}

HD inline void compile(const View &v, const Back &k, u32 fn) {
    Fn &f = v.fn[fn];
    if (f.bad)
        return;
    u32 param_next[MaxParams];
    if (u32 why = fold(v, k, f, k.loads + (u64)fn * MaxParams * MaxElems))
        return reject(f, why);
    liveness(v, k, f, param_next);
    if (u32 why = allocate(v, k, f, param_next, code_of(k, f, fn), (f.ops_end - f.ops) * CodePerOp + CodeSlack))
        return reject(f, why);
}
HD inline void code_size(const View &v, const Back &k, u32 fn) {
    const Fn &f = v.fn[fn];
    u32 tmp[2 * Prologue];
    k.final_offset[fn] = f.bad ? 0 : (edge(f, true, tmp) + f.words + edge(f, false, tmp) + 3) & ~3u;  // 16-byte entry points
}
HD inline void publish(const View &v, const Back &k, u32 fn) {
    const Fn &f = v.fn[fn];
    if (f.bad)
        return;
    u32 *out = k.text + k.final_offset[fn], n = edge(f, true, out);
    const u32 *in = code_of(k, f, fn);
    for (u32 i = 0; i < f.words; ++i)
        out[n + i] = in[i];
    n += f.words;
    n += edge(f, false, out + n);
    for (; n & 3; ++n)
        out[n] = 0xd503201fu;
}
