// Data-parallel front end for straight-line integer functions.
//
// Accepts a function only if every token of its signature and body was
// understood and every rule rustc would enforce on it was checked here.
// Everything else is left to rustc. The same source builds for CUDA and for the
// flat CPU control: each phase is a function of (View, index).
#pragma once
#include <cstdint>
#include <cstring>

#ifdef __CUDACC__
#define HD __host__ __device__
#define HDI __host__ __device__ __forceinline__
#else
#define HD
#define HDI inline
#endif

using u8 = uint8_t;
using u16 = uint16_t;
using u32 = uint32_t;
using u64 = uint64_t;
using i32 = int32_t;
using i64 = int64_t;

constexpr u32 None = 0xffffffffu;

HDI u32 fetch_add(u32 *p, u32 v) {
#ifdef __CUDA_ARCH__
    return atomicAdd(p, v);
#else
    return __atomic_fetch_add(p, v, __ATOMIC_RELAXED);
#endif
}
HDI u32 fetch_or(u32 *p, u32 v) {
#ifdef __CUDA_ARCH__
    return atomicOr(p, v);
#else
    return __atomic_fetch_or(p, v, __ATOMIC_RELAXED);
#endif
}
HDI u32 cas(u32 *p, u32 expect, u32 v) {
#ifdef __CUDA_ARCH__
    return atomicCAS(p, expect, v);
#else
    __atomic_compare_exchange_n(p, &expect, v, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
    return expect;
#endif
}
HDI u32 load(const u32 *p) {
#ifdef __CUDA_ARCH__
    return *(const volatile u32 *)p;
#else
    return __atomic_load_n(p, __ATOMIC_ACQUIRE);
#endif
}
HDI int clz64(u64 x) {
#ifdef __CUDA_ARCH__
    return __clzll(x);
#else
    return x ? __builtin_clzll(x) : 64;
#endif
}
HDI int ctz64(u64 x) { return x ? 63 - clz64(x & (~x + 1)) : 64; }
HDI u64 mulhi(u64 a, u64 b) {
#ifdef __CUDA_ARCH__
    return __umul64hi(a, b);
#else
    return (u64)(((unsigned __int128)a * b) >> 64);
#endif
}

// ---------------------------------------------------------------- data

constexpr u32 Chunk = 128;      // bytes per lexer lane
constexpr u32 MaxParams = 12;
constexpr u32 MaxElems = 72;

// Integer types: log2(bytes) | signed << 3.
enum : u8 { U8 = 0, U16 = 1, U32 = 2, U64 = 3, U128 = 4, I8 = 8, I16 = 9, I32 = 10, I64 = 11, I128 = 12, BadTy = 0xff };
HDI u32 width(u8 t) { return 8u << (t & 7); }
HDI bool is_signed(u8 t) { return t & 8; }

struct I2 {
    i32 a, b;
};

enum ParamKind : u8 { ByValue, RefArray, MutScalar, MutArray };
struct Param {
    u32 name;  // token
    u16 len;
    u8 kind, ty, mut_pattern;
};

enum ItemKind : u8 { ItemOther, ItemType, ItemStruct, ItemImpl, ItemFn };
struct Item {
    u32 tok;   // keyword token
    u32 name;  // name token
    u32 file;
    u32 has;   // struct: bit 0 index, bit 1 index_mut
    u32 fn;    // function index
    u16 len;   // array length, 0 for scalar alias
    u8 kind, ty;
};

enum Helper : u8 { Generic, AddCarry, SubBorrow, MulWide, Select };
struct Fn {
    u32 item, file, name;
    u32 open, close;  // boundary indices of { and }
    u32 bad;          // first reason for rejection
    u32 ops, ops_end;
    u32 words;        // emitted instructions
    u32 frame, saved; // stack bytes, callee-saved mask
    u16 params;
    u8 helper, helper_wide, usable;  // usable: signature understood
    Param param[MaxParams];
};

enum Code : u8 {
    Nop, Const, Load, Store, Add, Sub, Mul, UMulH, And, Orr, Eor, Not, Shl, Shr, Asr, Extr, Uxt, Sxt, AddC, SubB, Sel,
    Copy, Arg, Mask,   // sign-extended low byte of -a
    Blend,  // per bit a ? c : b
    Gather, // a + (bytes of a parameter, little endian) << shift
    MAdd    // a * b + c

};
// flags
constexpr u8 W = 1;       // 32-bit form, result zero-extended
constexpr u8 Lint = 2;    // user arithmetic, constant overflow is a rustc error
constexpr u8 Narrow = 4;  // Mul reads only the low halves

// Value references. An operation i defines values 2i and 2i+1.
constexpr u32 Zero = 0xfffffffeu;
constexpr u32 VarTag = 0x80000000u;  // variable << 1 | half, resolved after emission
struct Op {
    u8 code, flags, aux, ty;  // aux: shift, extension width or parameter
    u32 a, b, c;
    u64 imm;                  // constant, byte offset for memory, or a fused shift
};

struct Var {
    u32 name;  // token
    u32 writes, uses;
    u32 lo, hi;
    u8 ty, mut_, param;
};

struct View {
    const u8 *src;
    u32 bytes;
    const u32 *file;  // files + 1 starts
    u32 files, chunks, tokens, bounds, items, fns, vars, ops;
    u32 least;        // smallest statement count worth compiling here
    u32 strict;       // no lint cap: refuse whatever rustc would warn about
    u32 *file_bad, *file_has;
    u32 *map, *start, *count, *offset;
    u32 *tpos, *thash;
    u16 *tlen;
    u8 *tkind;
    I2 *depth;
    u32 *bcount, *icount, *ccount;
    u32 *bound, *closes;  // tokens of statement boundaries, closing boundaries
    Item *item;
    Fn *fn;
    u32 *fn_item;
    u32 *symbols;
    u32 symbol_mask;
    Var *var;
    u32 *names;
    u32 name_mask;
    u32 *owner;      // boundary to function
    u32 *op_count, *op_offset;
    Op *op;
};

enum FileHas : u32 { HasWrapper = 1, HasArray = 2, HasArrayMut = 4, HasParens = 8 };

// Rejection reasons, for diagnosis only. Zero means accepted.
enum Reason : u32 {
    Ok, FileRejected, Signature, Duplicate, Syntax, Types, Literal, Unknown, Borrow, Unused, Index, Callee, Order,
    Overflow, Capacity, CarryRange, Attributes, Small
};

HDI void reject(Fn &f, u32 why) { cas(&f.bad, 0, why); }

// ---------------------------------------------------------------- lexer

// States: 0 code, 1 slash, 2 line comment, 3 block, 4 block star, 5 block slash, 6 nested or unsupported.
HDI u32 step(u32 s, u8 c) {
    switch (s) {
    case 0: return c == '/' ? 1 : 0;
    case 1: return c == '/' ? 2 : c == '*' ? 3 : 0;
    case 2: return c == '\n' ? 0 : 2;
    case 3: return c == '*' ? 4 : c == '/' ? 5 : 3;
    case 4: return c == '/' ? 0 : c == '*' ? 4 : 3;
    case 5: return c == '*' ? 6 : c == '/' ? 5 : 3;
    default: return 6;
    }
}
constexpr u32 Identity = 0 | 1 << 3 | 2 << 6 | 3 << 9 | 4 << 12 | 5 << 15 | 6 << 18;
struct Compose {
    HDI u32 operator()(u32 f, u32 g) const {
        u32 r = 0;
        for (u32 s = 0; s < 7; ++s)
            r |= (g >> (3 * ((f >> (3 * s)) & 7)) & 7) << (3 * s);
        return r;
    }
};
HDI bool word(u8 c) {
    return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || c == '_';
}

HD inline void lex_map(const View &v, u32 i) {
    u32 b = i * Chunk, e = b + Chunk < v.bytes ? b + Chunk : v.bytes;
    u8 s[7] = {0, 1, 2, 3, 4, 5, 6};
    for (; b < e; ++b) {
        u8 c = v.src[b];
        if (c != '/' && c != '*' && c != '\n') {
            // Common bytes only leave the transient states.
            for (u32 k = 0; k < 7; ++k)
                s[k] = s[k] == 1 ? 0 : s[k] == 4 || s[k] == 5 ? 3 : s[k];
        } else
            for (u32 k = 0; k < 7; ++k)
                s[k] = step(s[k], c);
    }
    u32 r = 0;
    for (u32 k = 0; k < 7; ++k)
        r |= (u32)s[k] << (3 * k);
    v.map[i] = r;
}

HDI u32 file_of(const View &v, u32 pos) {
    u32 lo = 0, hi = v.files;
    while (hi - lo > 1) {
        u32 m = (lo + hi) / 2;
        if (v.file[m] <= pos)
            lo = m;
        else
            hi = m;
    }
    return lo;
}

template <bool Emit> HD inline void lex_tokens(const View &v, u32 i) {
    u32 b = i * Chunk, e = b + Chunk < v.bytes ? b + Chunk : v.bytes;
    u32 s = v.start[i] & 7, n = Emit ? v.offset[i] : 0;
    auto put = [&](u32 pos, u8 kind, u32 len, u32 hash) {
        if (Emit) {
            v.tpos[n] = pos;
            v.tkind[n] = kind;
            v.tlen[n] = (u16)len;
            v.thash[n] = hash;
        }
        ++n;
    };
    for (; b < e; ++b) {
        u8 c = v.src[b];
        u32 t = step(s, c);
        if (s == 1 && t == 0)
            put(b - 1, '/', 1, 0);
        if (s <= 1 && t == 0 && c > ' ') {
            if (word(c)) {
                if (!(s == 0 && b && word(v.src[b - 1]))) {
                    u32 h = 2166136261u, k = b;
                    for (; k < v.bytes && word(v.src[k]); ++k)
                        h = (h ^ v.src[k]) * 16777619u;
                    u32 len = k - b;
                    put(b, c <= '9' ? '0' : 'a', len > 0xffff ? 0xffff : len, h);
                }
            } else {
                // Literals that could hide delimiters or comment markers.
                if (Emit && (c == '"' || (c == '\'' && b + 2 < v.bytes &&
                                          (v.src[b + 2] == '\'' || v.src[b + 1] == '\\')) || c >= 0x7f))
                    v.file_bad[file_of(v, b)] = 1;
                put(b, c, 1, 0);
            }
        }
        if (Emit && t == 6)
            v.file_bad[file_of(v, b)] = 1;
        s = t;
    }
    if (!Emit)
        v.count[i] = n;
}

// ---------------------------------------------------------------- token helpers

HDI bool is(const View &v, u32 t, const char *text) {
    if (t >= v.tokens)
        return false;
    u32 n = v.tlen[t];
    const u8 *p = v.src + v.tpos[t];
    for (u32 i = 0; i < n; ++i)
        if (!text[i] || (u8)text[i] != p[i])
            return false;
    return text[n] == 0;
}
HDI bool same(const View &v, u32 a, u32 b) {
    if (v.thash[a] != v.thash[b] || v.tlen[a] != v.tlen[b])
        return false;
    const u8 *p = v.src + v.tpos[a], *q = v.src + v.tpos[b];
    for (u32 i = 0; i < v.tlen[a]; ++i)
        if (p[i] != q[i])
            return false;
    return true;
}
HDI u8 kind(const View &v, u32 t) { return t < v.tokens ? v.tkind[t] : 0; }

HDI u8 primitive(const View &v, u32 t) {
    if (kind(v, t) != 'a')
        return BadTy;
    const u8 *p = v.src + v.tpos[t];
    u32 n = v.tlen[t];
    u8 s = p[0] == 'i' ? 8 : 0;
    if (p[0] != 'u' && p[0] != 'i')
        return BadTy;
    if (n == 2 && p[1] == '8')
        return U8 | s;
    if (n == 3 && p[1] == '1' && p[2] == '6')
        return U16 | s;
    if (n == 3 && p[1] == '3' && p[2] == '2')
        return U32 | s;
    if (n == 3 && p[1] == '6' && p[2] == '4')
        return U64 | s;
    if (n == 4 && p[1] == '1' && p[2] == '2' && p[3] == '8')
        return U128 | s;
    return BadTy;
}

// Decimal or hexadecimal without suffix or separators.
HDI bool number(const View &v, u32 t, u64 &out) {
    if (kind(v, t) != '0')
        return false;
    const u8 *p = v.src + v.tpos[t];
    u32 n = v.tlen[t];
    out = 0;
    if (n > 2 && p[0] == '0' && p[1] == 'x') {
        if (n > 18)
            return false;
        for (u32 i = 2; i < n; ++i) {
            u8 c = p[i];
            u32 d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : 99;
            if (d == 99)
                return false;
            out = out << 4 | d;
        }
        return true;
    }
    if (n > 18)
        return false;
    for (u32 i = 0; i < n; ++i) {
        if (p[i] < '0' || p[i] > '9')
            return false;
        out = out * 10 + (p[i] - '0');
    }
    return true;
}

// ---------------------------------------------------------------- structure

HD inline void depth_delta(const View &v, u32 t) {
    u8 k = v.tkind[t];
    v.depth[t] = {k == '{' ? 1 : k == '}' ? -1 : 0, k == '(' || k == '[' ? 1 : k == ')' || k == ']' ? -1 : 0};
}
struct AddI2 {
    HDI I2 operator()(I2 x, I2 y) const { return {x.a + y.a, x.b + y.b}; }
};

HDI u8 boundary(const View &v, u32 t) {
    u8 k = v.tkind[t];
    I2 d = v.depth[t];
    if (d.b)
        return 0;
    return (k == ';' && d.a == 1) || (k == '{' && d.a == 0) || (k == '}' && d.a == 1) ? k : 0;
}
HDI u8 item_kind(const View &v, u32 t) {
    if (v.tkind[t] != 'a' || v.depth[t].a || v.depth[t].b)
        return ItemOther;
    return is(v, t, "fn") ? ItemFn : is(v, t, "type") ? ItemType : is(v, t, "struct") ? ItemStruct : is(v, t, "impl") ? ItemImpl : ItemOther;
}
HD inline void classify(const View &v, u32 t) {
    v.bcount[t] = boundary(v, t) != 0;
    v.ccount[t] = boundary(v, t) == '}';
    v.icount[t] = item_kind(v, t) != ItemOther;
    if (v.depth[t].a || v.depth[t].b)
        return;
    // Items that could introduce names we do not track make the whole file ineligible.
    bool bad = false;
    if (v.tkind[t] == 'a')
        bad = is(v, t, "use") || is(v, t, "mod") || is(v, t, "extern") || is(v, t, "trait") || is(v, t, "enum") ||
              is(v, t, "union") || is(v, t, "static") || is(v, t, "unsafe") || is(v, t, "macro") ||
              (is(v, t, "const") && !is(v, t + 1, "fn") && kind(v, t - 1) != ',' && kind(v, t - 1) != '<');  // not a const generic
    else if (v.tkind[t] == '!')
        bad = !t || v.tkind[t - 1] != '#';
    if (bad)
        v.file_bad[file_of(v, v.tpos[t])] = 1;
}
HD inline void compact(const View &v, u32 t) {
    if (u8 k = boundary(v, t)) {
        v.bound[v.bcount[t]] = t;
        if (k == '}')
            v.closes[v.ccount[t]] = v.bcount[t];
    }
    if (u8 k = item_kind(v, t)) {
        Item &it = v.item[v.icount[t]];
        it.tok = t;
        it.name = t + 1;
        it.file = file_of(v, v.tpos[t]);
        it.has = 0;
        it.fn = None;
        it.len = 0;
        it.kind = k;
        it.ty = BadTy;
    }
}
HD inline void check_file(const View &v, u32 f) {
    // Every file must begin outside comments and brackets.
    u32 lo = 0, hi = v.tokens;
    while (lo < hi) {
        u32 m = (lo + hi) / 2;
        if (v.tpos[m] < v.file[f])
            lo = m + 1;
        else
            hi = m;
    }
    if (lo < v.tokens && (v.depth[lo].a || v.depth[lo].b))
        for (u32 k = 0; k < v.files; ++k)
            v.file_bad[k] = 1;
    // `#![allow(unused_parens)]` among the leading inner attributes.
    while (kind(v, lo) == '#' && kind(v, lo + 1) == '!' && kind(v, lo + 2) == '[') {
        if (is(v, lo + 3, "allow") && kind(v, lo + 4) == '(' && is(v, lo + 5, "unused_parens") && kind(v, lo + 6) == ')' &&
            kind(v, lo + 7) == ']')
            fetch_or(v.file_has + f, HasParens);
        while (lo < v.tokens && v.tkind[lo] != ']')
            ++lo;
        ++lo;
    }
}

// Match tokens against text whose tokens are separated by single spaces. $N captures an identifier.
// A token may also match through a scalar alias of the same file.
HD inline u32 find_symbol(const View &v, u32 file, u32 name);
HD inline bool match(const View &v, u32 t, const char *p, u32 file, u32 &capture, bool alias, u32 *end = nullptr) {
    while (*p) {
        if (t >= v.tokens)
            return false;
        const char *q = p;
        while (*q && *q != ' ')
            ++q;
        u32 n = (u32)(q - p);
        if (p[0] == '$') {
            if (v.tkind[t] != 'a')
                return false;
            if (p[1] == 'N')
                capture = t;
        } else {
            const u8 *s = v.src + v.tpos[t];
            bool eq = v.tlen[t] == n;
            for (u32 i = 0; eq && i < n; ++i)
                eq = s[i] == (u8)p[i];
            if (!eq) {
                if (!alias || v.tkind[t] != 'a')
                    return false;
                u32 i = find_symbol(v, file, t);
                if (i == None || v.item[i].kind != ItemType || v.item[i].len || n != 2 || p[1] != '8' ||
                    v.item[i].ty != (p[0] == 'u' ? U8 : p[0] == 'i' ? I8 : BadTy))
                    return false;
            }
        }
        ++t;
        p = *q ? q + 1 : q;
    }
    if (end)
        *end = t;
    return true;
}

// The tokens before an item must be the end of another item, inner attributes, or one allowed attribute.
HD inline bool clean_start(const View &v, u32 t, const char *attribute, u32 attribute_tokens) {
    u32 none;
    for (u32 pass = 0; pass < 2; ++pass) {
        if (!t || file_of(v, v.tpos[t - 1]) != file_of(v, v.tpos[t]))
            return true;
        u8 k = v.tkind[t - 1];
        if (k == ';' || k == '}')
            return true;
        if (k != ']')
            return false;
        u32 b = t - 1;
        for (u32 n = 0; b && n < 24 && v.tkind[b] != '['; ++n)
            --b;
        if (v.tkind[b] != '[' || b < 1)
            return false;
        if (v.tkind[b - 1] == '!')
            return true;
        if (pass || !attribute || t < attribute_tokens || !match(v, t - attribute_tokens, attribute, 0, none, false))
            return false;
        t -= attribute_tokens;
    }
    return false;
}

HDI u32 mix(u32 h, u32 k) {
    h ^= k * 0x9e3779b1u;
    h ^= h >> 15;
    h *= 0x85ebca77u;
    return h ^ h >> 13;
}
HD inline u32 find_symbol(const View &v, u32 file, u32 name) {
    for (u32 h = mix(v.thash[name], file) & v.symbol_mask;; h = (h + 1) & v.symbol_mask) {
        u32 e = load(v.symbols + h);
        if (!e)
            return None;
        const Item &it = v.item[e - 1];
        if (it.file == file && same(v, it.name, name))
            return e - 1;
    }
}

// `[T; N]` or a scalar primitive starting at t. Advances t.
HD inline bool bare_type(const View &v, u32 &t, u8 &ty, u16 &len) {
    len = 0;
    if (kind(v, t) == '[') {
        u64 n;
        ty = primitive(v, t + 1);
        if (ty == BadTy || width(ty) > 64 || kind(v, t + 2) != ';' || !number(v, t + 3, n) || !n || n > MaxElems ||
            kind(v, t + 4) != ']')
            return false;
        len = (u16)n;
        t += 5;
        return true;
    }
    ty = primitive(v, t);
    ++t;
    return ty != BadTy;
}

HD inline void declare(const View &v, u32 i) {
    Item &it = v.item[i];
    u32 t = it.tok, cap = None;
    if (it.kind == ItemImpl)
        return;
    if (kind(v, it.name) != 'a') {
        v.file_bad[it.file] = 1;
        return;
    }
    // A local definition of a primitive name would change every type in the file.
    if (primitive(v, it.name) != BadTy)
        v.file_bad[it.file] = 1;
    if (it.kind == ItemType) {
        u32 e = t + 3;
        bool ok = t && is(v, t - 1, "pub") && clean_start(v, t - 1, nullptr, 0) && kind(v, t + 2) == '=' &&
                  bare_type(v, e, it.ty, it.len) && kind(v, e) == ';';
        if (!ok)
            it.ty = BadTy;
    } else if (it.kind == ItemStruct) {
        if (match(v, t, "struct IndexConst < T : ? Sized > ( T ) ;", it.file, cap, false)) {
            if (clean_start(v, t, nullptr, 0))
                fetch_or(v.file_has + it.file, HasWrapper);
        } else {
            u32 e = t + 4;
            bool ok = t && is(v, t - 1, "pub") && clean_start(v, t - 1, "# [ derive ( Clone , Copy ) ]", 9) &&
                      kind(v, t + 2) == '(' && is(v, t + 3, "pub") && kind(v, e) == '[' &&
                      bare_type(v, e, it.ty, it.len) && kind(v, e) == ')' && kind(v, e + 1) == ';';
            if (!ok)
                it.ty = BadTy;
        }
    }
    for (u32 h = mix(v.thash[it.name], it.file) & v.symbol_mask;; h = (h + 1) & v.symbol_mask) {
        u32 e = cas(v.symbols + h, 0, i + 1);
        if (!e)
            return;
        const Item &o = v.item[e - 1];
        if (o.file == it.file && same(v, o.name, it.name)) {
            v.file_bad[it.file] = 1;  // cfg alternatives or an error, either way not ours
            return;
        }
    }
}

HD inline void declare_impl(const View &v, u32 i) {
    Item &it = v.item[i];
    if (it.kind != ItemImpl || !clean_start(v, it.tok, nullptr, 0))
        return;
    u32 cap = None;
    auto wrapper = [&](u32 bit) {
        u32 s = find_symbol(v, it.file, cap);
        if (s != None && v.item[s].kind == ItemStruct)
            fetch_or(&v.item[s].has, bit);
    };
    if (match(v, it.tok, "impl < ' a , T , const N : usize > IndexConst < & ' a [ T ; N ] > { # [ inline ( always ) ] # [ allow ( unused ) ] const fn index ( self , i : usize ) - > & ' a T { & self . 0 [ i ] } }", it.file, cap, false))
        fetch_or(v.file_has + it.file, HasArray);
    else if (match(v, it.tok, "impl < ' a , ' b , T , const N : usize > IndexConst < & ' a mut & ' b mut [ T ; N ] > { # [ inline ( always ) ] # [ allow ( unused ) ] const fn index_mut ( self , i : usize ) - > & ' a mut T { & mut self . 0 [ i ] } }", it.file, cap, false))
        fetch_or(v.file_has + it.file, HasArrayMut);
    else if (match(v, it.tok, "impl < ' a > IndexConst < & ' a $N > { # [ allow ( unused ) ] # [ inline ( always ) ] const fn index ( self , i : usize ) - > & ' a $E { & self . 0 . 0 [ i ] } }", it.file, cap, false))
        wrapper(1);
    else if (match(v, it.tok, "impl < ' a , ' b > IndexConst < & ' a mut & ' b mut $N > { # [ allow ( unused ) ] # [ inline ( always ) ] const fn index_mut ( self , i : usize ) - > & ' a mut $E { & mut self . 0 . 0 [ i ] } }", it.file, cap, false))
        wrapper(2);
}

// A scalar type name: primitive or alias.
HD inline u8 scalar(const View &v, u32 file, u32 t) {
    u8 p = primitive(v, t);
    if (p != BadTy || kind(v, t) != 'a')
        return p;
    u32 s = find_symbol(v, file, t);
    return s != None && v.item[s].kind == ItemType && !v.item[s].len ? v.item[s].ty : (u8)BadTy;
}

HD inline void signature(const View &v, u32 i) {
    Item &it = v.item[i];
    if (it.kind != ItemFn)
        return;
    Fn &f = v.fn[it.fn];
    f.item = i;
    f.file = it.file;
    f.name = it.name;
    f.bad = 0;
    f.params = 0;
    f.helper = Generic;
    f.helper_wide = f.usable = 0;
    f.open = f.close = 0;
    f.words = 0;
    f.ops = f.ops_end = 0;
    u32 t = it.tok;
    for (u32 p = 0; p < MaxParams; ++p) {
        Var &x = v.var[v.bounds + it.fn * MaxParams + p];
        x = Var{None, 0, 0, None, None, BadTy, 0, 1};
    }
    if (v.file_bad[it.file])
        return reject(f, FileRejected);
    if (t < 2 || !is(v, t - 1, "const") || !is(v, t - 2, "pub") || !clean_start(v, t - 2, "# [ inline ]", 4))
        return reject(f, Attributes);
    if (kind(v, t + 2) != '(')
        return reject(f, Signature);
    t += 3;
    while (kind(v, t) != ')') {
        if (f.params == MaxParams)
            return reject(f, Signature);
        Param &p = f.param[f.params];
        p = Param{};
        if (is(v, t, "mut")) {
            p.mut_pattern = 1;
            ++t;
        }
        p.name = t;
        if (kind(v, t) != 'a' || kind(v, t + 1) != ':')
            return reject(f, Signature);
        t += 2;
        bool ref = false, mut_ = false;
        if (kind(v, t) == '&') {
            ref = true;
            ++t;
            if (is(v, t, "mut")) {
                mut_ = true;
                ++t;
            }
        }
        if (kind(v, t) == '[') {
            if (!bare_type(v, t, p.ty, p.len))
                return reject(f, Signature);
            if (!(v.file_has[it.file] & (mut_ ? HasArrayMut : HasArray)))
                p.ty = BadTy;
        } else {
            p.ty = primitive(v, t);
            if (p.ty == BadTy) {
                u32 s = kind(v, t) == 'a' ? find_symbol(v, it.file, t) : None;
                if (s == None || v.item[s].ty == BadTy)
                    return reject(f, Signature);
                p.ty = v.item[s].ty;
                p.len = v.item[s].len;
                if (v.item[s].kind == ItemStruct) {
                    if (!(v.item[s].has & (mut_ ? 2 : 1)))
                        p.ty = BadTy;
                } else if (v.item[s].kind != ItemType)
                    return reject(f, Signature);
                else if (p.len && !(v.file_has[it.file] & (mut_ ? HasArrayMut : HasArray)))
                    p.ty = BadTy;
            }
            ++t;
        }
        if (p.ty == BadTy || width(p.ty) > 64)
            return reject(f, Signature);
        if (p.len && !(v.file_has[it.file] & HasWrapper))
            return reject(f, Signature);
        if (ref && !mut_ && !p.len)
            return reject(f, Signature);
        if (!ref && p.len)
            return reject(f, Signature);
        p.kind = !ref ? ByValue : !mut_ ? RefArray : p.len ? MutArray : MutScalar;
        // `mut` is needed exactly where `&mut out` is taken.
        if (p.mut_pattern != (p.kind == MutArray))
            return reject(f, Signature);
        ++f.params;
        if (kind(v, t) == ',')
            ++t;
        else if (kind(v, t) != ')')
            return reject(f, Signature);
    }
    ++t;
    if (kind(v, t) != '{')
        return reject(f, Signature);
    f.open = v.bcount[t];
    u32 c = v.ccount[t];
    f.close = v.closes[c];
    // No tail expression.
    u32 last = v.bound[f.close] - 1;
    if (v.tkind[last] != ';' && last != t)
        return reject(f, Syntax);
    f.usable = 1;
    if (v.strict && !(v.file_has[it.file] & HasParens))
        return reject(f, Attributes);
}

// Recognize the full-width carry, multiply and select helpers by their complete definition.
HD inline void helpers(const View &v, u32 i) {
    Fn &f = v.fn[i];
    if (!f.usable || f.close - f.open > 8)
        return;
    if (f.close - f.open - 1 < v.least)
        reject(f, Small);
    u32 t = v.item[f.item].tok + 2, cap;
    auto try_ = [&](const char *p, u8 h, u8 wide) {
        if (!f.helper && match(v, t, p, f.file, cap, true)) {
            f.helper = h;
            f.helper_wide = wide;
        }
    };
    try_("( out1 : & mut u64 , out2 : & mut u8 , arg1 : u8 , arg2 : u64 , arg3 : u64 ) { let x1 : u128 = ( ( ( arg1 as u128 ) + ( arg2 as u128 ) ) + ( arg3 as u128 ) ) ; let x2 : u64 = ( ( x1 & ( 0xffffffffffffffff as u128 ) ) as u64 ) ; let x3 : u8 = ( ( x1 > > 64 ) as u8 ) ; * out1 = x2 ; * out2 = x3 ; }", AddCarry, 1);
    try_("( out1 : & mut u32 , out2 : & mut u8 , arg1 : u8 , arg2 : u32 , arg3 : u32 ) { let x1 : u64 = ( ( ( arg1 as u64 ) + ( arg2 as u64 ) ) + ( arg3 as u64 ) ) ; let x2 : u32 = ( ( x1 & ( 0xffffffff as u64 ) ) as u32 ) ; let x3 : u8 = ( ( x1 > > 32 ) as u8 ) ; * out1 = x2 ; * out2 = x3 ; }", AddCarry, 0);
    try_("( out1 : & mut u64 , out2 : & mut u8 , arg1 : u8 , arg2 : u64 , arg3 : u64 ) { let x1 : i128 = ( ( ( arg2 as i128 ) - ( arg1 as i128 ) ) - ( arg3 as i128 ) ) ; let x2 : i8 = ( ( x1 > > 64 ) as i8 ) ; let x3 : u64 = ( ( x1 & ( 0xffffffffffffffff as i128 ) ) as u64 ) ; * out1 = x3 ; * out2 = ( ( ( 0x0 as i8 ) - ( x2 as i8 ) ) as u8 ) ; }", SubBorrow, 1);
    try_("( out1 : & mut u32 , out2 : & mut u8 , arg1 : u8 , arg2 : u32 , arg3 : u32 ) { let x1 : i64 = ( ( ( arg2 as i64 ) - ( arg1 as i64 ) ) - ( arg3 as i64 ) ) ; let x2 : i8 = ( ( x1 > > 32 ) as i8 ) ; let x3 : u32 = ( ( x1 & ( 0xffffffff as i64 ) ) as u32 ) ; * out1 = x3 ; * out2 = ( ( ( 0x0 as i8 ) - ( x2 as i8 ) ) as u8 ) ; }", SubBorrow, 0);
    try_("( out1 : & mut u64 , out2 : & mut u64 , arg1 : u64 , arg2 : u64 ) { let x1 : u128 = ( ( arg1 as u128 ) * ( arg2 as u128 ) ) ; let x2 : u64 = ( ( x1 & ( 0xffffffffffffffff as u128 ) ) as u64 ) ; let x3 : u64 = ( ( x1 > > 64 ) as u64 ) ; * out1 = x2 ; * out2 = x3 ; }", MulWide, 1);
    try_("( out1 : & mut u64 , arg1 : u8 , arg2 : u64 , arg3 : u64 ) { let x1 : u8 = ( ! ( ! arg1 ) ) ; let x2 : u64 = ( ( ( ( ( ( 0x0 as i8 ) - ( x1 as i8 ) ) as i8 ) as i128 ) & ( 0xffffffffffffffff as i128 ) ) as u64 ) ; let x3 : u64 = ( ( x2 & arg3 ) | ( ( ! x2 ) & arg2 ) ) ; * out1 = x3 ; }", Select, 1);
    try_("( out1 : & mut u32 , arg1 : u8 , arg2 : u32 , arg3 : u32 ) { let x1 : u8 = ( ! ( ! arg1 ) ) ; let x2 : u32 = ( ( ( ( ( ( 0x0 as i8 ) - ( x1 as i8 ) ) as i8 ) as i64 ) & ( 0xffffffff as i64 ) ) as u32 ) ; let x3 : u32 = ( ( x2 & arg3 ) | ( ( ! x2 ) & arg2 ) ) ; * out1 = x3 ; }", Select, 0);
}

// ---------------------------------------------------------------- names

HDI u32 name_hash(const View &v, u32 fn, u32 name) { return mix(v.thash[name] * 31 + 7, fn) & v.name_mask; }

HD inline void bind(const View &v, u32 fn, u32 var) {
    Var &x = v.var[var];
    // A tuple struct of the same name turns the binding into a pattern.
    u32 s = find_symbol(v, v.fn[fn].file, x.name);
    if (s != None && v.item[s].kind != ItemFn)
        return reject(v.fn[fn], Unknown);
    for (u32 h = name_hash(v, fn, x.name);; h = (h + 1) & v.name_mask) {
        u32 e = cas(v.names + h, 0, var + 1);
        if (!e)
            return;
        u32 o = e - 1;
        u32 of = o >= v.bounds ? (o - v.bounds) / MaxParams : v.owner[o];
        if (of == fn && same(v, v.var[o].name, x.name))
            return reject(v.fn[fn], Duplicate);
    }
}
HD inline u32 find_var(const View &v, u32 fn, u32 name) {
    for (u32 h = name_hash(v, fn, name);; h = (h + 1) & v.name_mask) {
        u32 e = v.names[h];
        if (!e)
            return None;
        u32 o = e - 1;
        u32 of = o >= v.bounds ? (o - v.bounds) / MaxParams : v.owner[o];
        if (of == fn && same(v, v.var[o].name, name))
            return o;
    }
}

// Give each statement boundary its function. Functions own [open + 1, close).
HD inline void own(const View &v, u32 b) {
    v.owner[b] = None;
    u32 t = v.bound[b];
    if (v.tkind[t] != ';')
        return;
    u32 i = v.icount[t];
    if (!i)
        return;
    const Item &it = v.item[i - 1];
    if (it.kind == ItemFn)
        v.owner[b] = it.fn;
}

HD inline void bind_params(const View &v, u32 fn) {
    Fn &f = v.fn[fn];
    if (f.bad)
        return;
    for (u32 p = 0; p < f.params; ++p) {
        u32 x = v.bounds + fn * MaxParams + p;
        v.var[x].name = f.param[p].name;
        v.var[x].ty = f.param[p].ty;
        bind(v, fn, x);
    }
}

HD inline void bind_let(const View &v, u32 b) {
    Var &x = v.var[b];
    x = Var{None, 0, 0, None, None, BadTy, 0, 0};
    u32 fn = v.owner[b];
    if (fn == None || v.fn[fn].bad)
        return;
    u32 t = v.bound[b - 1] + 1;
    if (!is(v, t, "let"))
        return;
    ++t;
    if (is(v, t, "mut")) {
        x.mut_ = 1;
        ++t;
    }
    if (kind(v, t) != 'a' || kind(v, t + 1) != ':' || kind(v, t + 3) != '=')
        return reject(v.fn[fn], Syntax);
    x.name = t;
    x.ty = scalar(v, v.fn[fn].file, t + 2);
    if (x.ty == BadTy)
        return reject(v.fn[fn], Types);
    bind(v, fn, b);
}
