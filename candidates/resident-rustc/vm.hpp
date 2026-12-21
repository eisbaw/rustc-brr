#pragma once
#include "vfs.hpp"
struct Frame {
    U pc, base, stack, branch, results, index;
};
struct Label {
    U stack, target, loop, results;
};
constexpr U MaxValues = 1 << 20, MaxFrames = 65536, MaxLabels = 1 << 19;
template <class T> DEVICE T real(L bits) {
    T v;
    memcpy(&v, &bits, sizeof(v));
    return v;
}
template <class T> DEVICE L bits(T v) {
    L word = 0;
    memcpy(&word, &v, sizeof(v));
    return word;
}
DEVICE U leading(L v) {
#ifdef __CUDA_ARCH__
    return __clzll(v);
#else
    return v ? __builtin_clzll(v) : 64;
#endif
}
DEVICE U trailing(L v) {
#ifdef __CUDA_ARCH__
    return v ? __ffsll(v) - 1 : 64;
#else
    return v ? __builtin_ctzll(v) : 64;
#endif
}
DEVICE U ones(L v) {
#ifdef __CUDA_ARCH__
    return __popcll(v);
#else
    return __builtin_popcountll(v);
#endif
}
// Wasm min/max propagate NaNs and order -0 before +0.
template <class T> DEVICE T extremum(T a, T b, bool maximum) {
    if (isnan(a) || isnan(b))
        return a + b;
    if (a == b)
        return (bool(signbit(a)) == maximum) ? b : a;
    return (a > b) == maximum ? a : b;
}
struct NoProgress {
    DEVICE void operator()(L) const {}
};
template <U Values, U Frames, U Labels> struct Machine : Vfs {
    const Op *ops;
    const Fn *fn;
    const U *table;
    U size, limit, pc, base, sp, fp, lp, called, high;
    L *values, *globals;
    Frame *frames;
    Label *labels;
    DEVICE void enter(U index) {
        const auto f = fn[index];
        ++called;
        if (fp >= Frames || sp + f.locals + 16 >= Values || lp >= Labels) {
            trap = 5;
            return;
        }
        U first = sp - f.params;
        if (f.host) {
            L ret = io(f.host, values + first);
            sp = first;
            if (f.results)
                values[sp++] = ret;
            return;
        }
        frames[fp++] = {pc, base, first, lp, f.results, index};
        if (fp > high)
            high = fp;
        base = first;
        for (U j = 0; j < f.locals; ++j)
            values[sp++] = 0;
        labels[lp++] = {sp, f.end - 1, 0, f.results};
        pc = f.begin;
    }
    DEVICE void leave() {
        auto f = frames[--fp];
        if (f.results)
            values[f.stack] = values[sp - 1];
        sp = f.stack + f.results;
        base = f.base;
        lp = f.branch;
        pc = f.pc;
        if (fp == 0)
            exitcode = 0;
    }
    DEVICE void jump(U depth) {
        if (lp - depth - 1 == frames[fp - 1].branch) {
            leave();
            return;
        }
        auto l = labels[lp - depth - 1];
        if (l.results)
            values[l.stack] = values[sp - 1];
        sp = l.stack + l.results;
        lp -= depth + 1 - l.loop;
        pc = l.target;
    }
    template <class Progress = NoProgress>
    DEVICE void run(U start, L fuel, Progress progress = {}) {
        exitcode = Invalid;
        enter(start);
        while (!trap && exitcode == Invalid && ++steps <= fuel) {
            progress(steps);
            if (sp + 16 >= Values || lp >= Labels) {
                trap = 5;
                break;
            }
            const Op s = ops[pc++];
            const U op = s.code;
            switch (op) {
            case 0:
                trap = 1;
                break;
            case 1:
                break;
            case 2:
            case 3:
            case 4: {
                bool take = op != 4 || U(values[--sp]);
                labels[lp++] = {sp, op == 3 ? pc : s.b, U(op == 3), op == 3 ? 0 : s.a};
                if (!take)
                    pc = s.c;
                break;
            }
            case 5:
                jump(0);
                break;
            case 11:
                if (lp == frames[fp - 1].branch + 1)
                    leave();
                else
                    --lp;
                break;
            case 12:
                jump(s.a);
                break;
            case 13:
                if (U(values[--sp]))
                    jump(s.a);
                break;
            case 14: {
                U i = values[--sp];
                jump(ops[pc + (i < s.a ? i : s.a)].a);
                break;
            }
            case 15:
                leave();
                break;
            case 16:
                enter(s.a);
                break;
            case 17: {
                U i = values[--sp];
                if (i >= size || table[i] == Invalid || fn[table[i]].index != s.a) {
                    trap = 2;
                    break;
                }
                enter(table[i]);
                break;
            }
            case 26:
                --sp;
                break;
            case 27:
                sp -= 2;
                if (!U(values[sp + 1]))
                    values[sp - 1] = values[sp];
                break;
            case 32:
                values[sp++] = values[base + s.a];
                break;
            case 33:
                values[base + s.a] = values[--sp];
                break;
            case 34:
                values[base + s.a] = values[sp - 1];
                break;
            case 35:
                values[sp++] = globals[s.a];
                break;
            case 36:
                globals[s.a] = values[--sp];
                break;
            case 63:
                values[sp++] = pages;
                break;
            case 64: {
                U delta = values[sp - 1];
                values[sp - 1] = Invalid;
                if (delta <= limit - pages) {
                    values[sp - 1] = pages;
                    pages += delta;
                }
                break;
            }
            case 65:
            case 67:
                values[sp++] = s.a;
                break;
            case 66:
            case 68:
                values[sp++] = s.a | (L(s.b) << 32);
                break;
            case 266:
            case 267: {
                U n = values[--sp], src = values[--sp], dst = values[--sp];
                B *p = ptr(dst, n);
                if (!p)
                    break;
                if (op == 267)
                    memset(p, src, n);
                else if (auto q = ptr(src, n)) {
                    if (dst < src && src - dst < n)
                        for (U j = 0; j < n; ++j)
                            p[j] = q[j];
                    else if (dst + n <= src || dst >= src + n)
                        memcpy(p, q, n);
                    else
                        for (U j = n; j > 0; --j)
                            p[j - 1] = q[j - 1];
                }
                break;
            }
            default:
                if (op >= 40 && op <= 62) {
                    constexpr U widths[] = {4, 8, 4, 8, 1, 1, 2, 2, 1, 1, 2, 2,
                                            4, 4, 4, 8, 4, 8, 1, 2, 1, 2, 4};
                    U n = widths[op - 40];
                    if (op >= 54) {
                        L v = values[--sp];
                        B *p = ptr(U(values[--sp]) + L(s.a), n);
                        if (p)
                            put(p, v, n);
                    } else {
                        B *p = ptr(U(values[sp - 1]) + L(s.a), n);
                        if (!p)
                            break;
                        L v = get(p, n);
                        if (op >= 44 && !(op & 1))
                            v = J(v << (64 - 8 * n)) >> (64 - 8 * n);
                        values[sp - 1] = (op == 44 || op == 46) ? U(v) : v;
                    }
                } else
                    numeric(op);
            }
        }
        if (steps > fuel)
            trap = 6;
    }
    DEVICE void numeric(U op) {
        bool binary = (op >= 70 && op <= 102 && op != 80) || (op >= 106 && op <= 120) ||
                      (op >= 124 && op <= 138) || (op >= 146 && op <= 152) ||
                      (op >= 160 && op <= 166);
        if (binary)
            --sp;
        L &d = values[sp - 1], a = d, b = values[sp];
        U x = a, y = b;
        switch (op) {
        case 69:
            d = !x;
            break;
        case 80:
            d = !a;
            break;
        case 103:
            d = leading(x) - 32;
            break;
        case 104:
            d = trailing(L(x) | (1ull << 32));
            break;
        case 105:
            d = ones(x);
            break;
        case 121:
            d = leading(a);
            break;
        case 122:
            d = trailing(a);
            break;
        case 123:
            d = ones(a);
            break;
        case 167:
            d = x;
            break;
        case 172:
            d = I(x);
            break;
        case 173:
            d = x;
            break;
        case 182:
            d = bits(float(real<double>(a)));
            break;
        case 187:
            d = bits(double(real<float>(a)));
            break;
        case 188:
        case 189:
        case 190:
        case 191:
            break;
        case 192:
            d = U(int8_t(x));
            break;
        case 193:
            d = U(int16_t(x));
            break;
        case 194:
            d = int8_t(x);
            break;
        case 195:
            d = int16_t(x);
            break;
        case 196:
            d = I(x);
            break;
        case 70:
            d = x == y;
            break;
        case 71:
            d = x != y;
            break;
        case 72:
            d = I(x) < I(y);
            break;
        case 73:
            d = x < y;
            break;
        case 74:
            d = I(x) > I(y);
            break;
        case 75:
            d = x > y;
            break;
        case 76:
            d = I(x) <= I(y);
            break;
        case 77:
            d = x <= y;
            break;
        case 78:
            d = I(x) >= I(y);
            break;
        case 79:
            d = x >= y;
            break;
        case 106:
            d = x + y;
            break;
        case 107:
            d = x - y;
            break;
        case 108:
            d = x * y;
            break;
        case 109:
            if (!y) {
                trap = 3;
                break;
            }
            if (x == (U(1) << 31) && y == ~U(0)) {
                trap = 3;
                break;
            }
            d = U(I(x) / I(y));
            break;
        case 110:
            if (!y) {
                trap = 3;
                break;
            }
            d = x / y;
            break;
        case 111:
            if (!y) {
                trap = 3;
                break;
            }
            if (x == (U(1) << 31) && y == ~U(0)) {
                d = 0;
                break;
            }
            d = U(I(x) % I(y));
            break;
        case 112:
            if (!y) {
                trap = 3;
                break;
            }
            d = x % y;
            break;
        case 113:
            d = x & y;
            break;
        case 114:
            d = x | y;
            break;
        case 115:
            d = x ^ y;
            break;
        case 116:
            d = x << (y & 31);
            break;
        case 117:
            d = U(I(x) >> (y & 31));
            break;
        case 118:
            d = x >> (y & 31);
            break;
        case 119:
            d = (x << (y & 31)) | (x >> (-y & 31));
            break;
        case 120:
            d = (x >> (y & 31)) | (x << (-y & 31));
            break;
        case 81:
            d = a == b;
            break;
        case 82:
            d = a != b;
            break;
        case 83:
            d = J(a) < J(b);
            break;
        case 84:
            d = a < b;
            break;
        case 85:
            d = J(a) > J(b);
            break;
        case 86:
            d = a > b;
            break;
        case 87:
            d = J(a) <= J(b);
            break;
        case 88:
            d = a <= b;
            break;
        case 89:
            d = J(a) >= J(b);
            break;
        case 90:
            d = a >= b;
            break;
        case 124:
            d = a + b;
            break;
        case 125:
            d = a - b;
            break;
        case 126:
            d = a * b;
            break;
        case 127:
            if (!b) {
                trap = 3;
                break;
            }
            if (a == (L(1) << 63) && b == ~L(0)) {
                trap = 3;
                break;
            }
            d = L(J(a) / J(b));
            break;
        case 128:
            if (!b) {
                trap = 3;
                break;
            }
            d = a / b;
            break;
        case 129:
            if (!b) {
                trap = 3;
                break;
            }
            if (a == (L(1) << 63) && b == ~L(0)) {
                d = 0;
                break;
            }
            d = L(J(a) % J(b));
            break;
        case 130:
            if (!b) {
                trap = 3;
                break;
            }
            d = a % b;
            break;
        case 131:
            d = a & b;
            break;
        case 132:
            d = a | b;
            break;
        case 133:
            d = a ^ b;
            break;
        case 134:
            d = a << (b & 63);
            break;
        case 135:
            d = L(J(a) >> (b & 63));
            break;
        case 136:
            d = a >> (b & 63);
            break;
        case 137:
            d = (a << (b & 63)) | (a >> (-b & 63));
            break;
        case 138:
            d = (a >> (b & 63)) | (a << (-b & 63));
            break;
        case 91:
            d = real<float>(a) == real<float>(b);
            break;
        case 92:
            d = real<float>(a) != real<float>(b);
            break;
        case 93:
            d = real<float>(a) < real<float>(b);
            break;
        case 94:
            d = real<float>(a) > real<float>(b);
            break;
        case 95:
            d = real<float>(a) <= real<float>(b);
            break;
        case 96:
            d = real<float>(a) >= real<float>(b);
            break;
        case 139:
            d = bits(fabs(real<float>(a)));
            break;
        case 140:
            d = bits(-(real<float>(a)));
            break;
        case 141:
            d = bits(ceil(real<float>(a)));
            break;
        case 142:
            d = bits(floor(real<float>(a)));
            break;
        case 143:
            d = bits(trunc(real<float>(a)));
            break;
        case 144:
            d = bits(nearbyint(real<float>(a)));
            break;
        case 145:
            d = bits(sqrt(real<float>(a)));
            break;
        case 146:
            d = bits(real<float>(a) + real<float>(b));
            break;
        case 147:
            d = bits(real<float>(a) - real<float>(b));
            break;
        case 148:
            d = bits(real<float>(a) * real<float>(b));
            break;
        case 149:
            d = bits(real<float>(a) / real<float>(b));
            break;
        case 150:
            d = bits(extremum(real<float>(a), real<float>(b), false));
            break;
        case 151:
            d = bits(extremum(real<float>(a), real<float>(b), true));
            break;
        case 152:
            d = bits(copysign(real<float>(a), real<float>(b)));
            break;
        case 178:
            d = bits(float(I(x)));
            break;
        case 179:
            d = bits(float(x));
            break;
        case 180:
            d = bits(float(J(a)));
            break;
        case 181:
            d = bits(float(a));
            break;
        case 97:
            d = real<double>(a) == real<double>(b);
            break;
        case 98:
            d = real<double>(a) != real<double>(b);
            break;
        case 99:
            d = real<double>(a) < real<double>(b);
            break;
        case 100:
            d = real<double>(a) > real<double>(b);
            break;
        case 101:
            d = real<double>(a) <= real<double>(b);
            break;
        case 102:
            d = real<double>(a) >= real<double>(b);
            break;
        case 153:
            d = bits(fabs(real<double>(a)));
            break;
        case 154:
            d = bits(-(real<double>(a)));
            break;
        case 155:
            d = bits(ceil(real<double>(a)));
            break;
        case 156:
            d = bits(floor(real<double>(a)));
            break;
        case 157:
            d = bits(trunc(real<double>(a)));
            break;
        case 158:
            d = bits(nearbyint(real<double>(a)));
            break;
        case 159:
            d = bits(sqrt(real<double>(a)));
            break;
        case 160:
            d = bits(real<double>(a) + real<double>(b));
            break;
        case 161:
            d = bits(real<double>(a) - real<double>(b));
            break;
        case 162:
            d = bits(real<double>(a) * real<double>(b));
            break;
        case 163:
            d = bits(real<double>(a) / real<double>(b));
            break;
        case 164:
            d = bits(extremum(real<double>(a), real<double>(b), false));
            break;
        case 165:
            d = bits(extremum(real<double>(a), real<double>(b), true));
            break;
        case 166:
            d = bits(copysign(real<double>(a), real<double>(b)));
            break;
        case 183:
            d = bits(double(I(x)));
            break;
        case 184:
            d = bits(double(x));
            break;
        case 185:
            d = bits(double(J(a)));
            break;
        case 186:
            d = bits(double(a));
            break;
        default: {
            U k = op >= 256 ? op - 256 : op <= 171 ? op - 168 : op - 174 + 4;
            if (k >= 8) {
                trap = 4;
                break;
            }
            double r = (k & 2) ? real<double>(a) : real<float>(a);
            U w = k < 4 ? 32 : 64;
            double hi = ldexp(1.0, w - !(k & 1)), lo = (k & 1) ? 0.0 : -hi;
            r = trunc(r);
            if (isnan(r) || r >= hi || r < lo) {
                if (op < 256) {
                    trap = 3;
                    break;
                }
                d = isnan(r) ? 0
                    : r < lo ? ((k & 1) ? 0 : 1ull << (w - 1))
                             : ((~0ull) >> (64 - w + !(k & 1)));
            } else
                d = (k & 1) ? L(r) : J(r);
            if (w == 32)
                d = U(d);
        }
        }
    }
};
using Vm = Machine<MaxValues, MaxFrames, MaxLabels>;
