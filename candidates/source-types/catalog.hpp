#pragma once
#include "../whole-source/lex.hpp"

// Byte offsets refer to the unchanged source file. No external generic,
// field, capture or monomorphization dictionary is accepted in this mode.
namespace types {
using namespace source;
constexpr U Magic = 0x33435253; // SRC3
constexpr U Max = 128, MaxTypes = 8, Variants = 8, Calls = 32, No = ~0u;
constexpr U Param = 255;
struct Variant {
    U name, tag, field;
};
struct Adt {
    U name, visible, sign, layout, count, fields[2];
    Variant variants[Variants];
};
struct Def {
    U name, visible, param, body, end, argc, args[3], vars[3], result;
    U closure, parent, captures[2];
};
struct Key { U def, subst; };
struct Edge { U node; Key key; };
struct Edges {
    U count;
    Edge data[Calls];
};
struct Program {
    U ntypes, ndefs, nkeys;
    Adt types[MaxTypes];
    Def defs[Max];
    Key keys[Max];
    Edges edges[Max];
    U layouts[MaxTypes];
};
__device__ U scalar(Cursor &c) {
    if (c.take("bool")) return Bool;
    if (c.take("u8")) return U8;
    if (c.take("u16")) return U16;
    if (c.take("u32")) return U32;
    if (c.take("u64")) return U64;
    if (c.take("usize")) return Usize;
    return Infer;
}
struct Reader : Cursor {
    Program &p;
    U error = 0;
    __device__ void check(bool valid, U code = Syntax) {
        if (!valid && !error) error = code;
    }
    __device__ U name() {
        U key = pos;
        check(ident());
        advance();
        return error ? 0 : key;
    }
    __device__ U type_name() {
        Cursor c = *this;
        if (scalar(c) || is("Copy") || is("Clone") || is("i8") || is("core"))
            check(false, Unsupported);
        return name();
    }
    __device__ U type(const Def &d) {
        if (U t = scalar(*this)) return t;
        U at = name();
        if (d.param != No && same(d.param, at)) return Param;
        for (U j = 0; j < p.ntypes; ++j)
            if (same(at, p.types[j].name)) return AdtBase + j;
        check(false, Unknown);
        return Infer;
    }
    __device__ U tag(bool sign) {
        bool negative = eat('-');
        U at = pos, v = 0;
        check(eat(Number) && (!negative || sign));
        if (error) return 0;
        for (U i = 0; i < tokens[at].len; ++i) {
            char d = text[at + i];
            check(digit(d));
            v = v * 10 + d - '0';
            check(v <= (sign ? (negative ? 128u : 127u) : 255u), Overflow);
        }
        return (negative ? 0u - v : v) & 255;
    }
    __device__ void adt(bool pub, U repr, bool copy) {
        if (p.ntypes >= MaxTypes) return check(false, Limit);
        Adt a{};
        a.visible = pub;
        a.sign = repr == 2;
        if (take("enum")) {
            check((repr == 1 || repr == 2) && !copy);
            a.name = type_name();
            check(eat('{'));
            while (!error && !eat('}')) {
                if (a.count == Variants) return check(false, Limit);
                auto &v = a.variants[a.count];
                v.name = name();
                if (eat('(')) {
                    v.field = scalar(*this);
                    check(v.field == U8 && eat(')'));
                    a.fields[1] = v.field;
                }
                check(eat('='));
                v.tag = tag(a.sign);
                for (U i = 0; i < a.count; ++i)
                    check(v.tag != a.variants[i].tag && !same(v.name, a.variants[i].name), Duplicate);
                ++a.count;
                if (!eat(',')) {
                    check(eat('}'));
                    break;
                }
            }
            check(a.count >= 2 && !error);
            a.fields[0] = U8;
        } else {
            check(take("struct") && repr == 3 && copy && !pub);
            a.name = type_name();
            check(eat('('));
            a.fields[0] = scalar(*this);
            check(eat(','));
            a.fields[1] = scalar(*this);
            check(a.fields[0] && a.fields[1] && eat(')') && eat(';'));
        }
        if (error) return;
        // AArch64 pair ABI. The second component has its own register.
        // Restrict repr(C) to increasing alignment and at most eight bytes.
        U x = size(a.fields[0]), y = a.fields[1] ? size(a.fields[1]) : 0;
        U align = max(x,y), bytes = y ? 2 * align : x;
        check((!y || y >= x) && bytes <= 8, Unsupported);
        a.layout = bytes | (align << 8) | (x << 16) | (y << 24) | ((y ? align : 0) << 28);
        for (U i = 0; i < p.ntypes; ++i)
            check(!same(a.name, p.types[i].name), Duplicate);
        p.layouts[p.ntypes] = a.layout;
        p.types[p.ntypes++] = a;
    }
    __device__ void arguments(Def &d, U close) {
        while (!error && !eat(close)) {
            if (d.argc >= 3) return check(false, Limit);
            U v = name();
            for (U j = 0; j < d.argc; ++j)
                check(!same(v, d.vars[j]), Duplicate);
            d.vars[d.argc] = v;
            check(eat(':'));
            d.args[d.argc++] = type(d);
            if (!eat(',')) {
                check(eat(close));
                break;
            }
        }
        check(eat(Arrow));
        d.result = type(d);
    }
    __device__ void body(Def &d) {
        check(eat('{'));
        d.body = pos;
        U level = 1;
        while (!error && level && peek() != End) {
            level += peek() == '{';
            level -= peek() == '}';
            advance();
        }
        check(!level);
        d.end = pos;
    }
    // A closure in this grammar can capture immutable scalar arguments.
    // Lift its environment into trailing parameters in declaration order.
    __device__ void closure(U parent) {
        if (p.ndefs >= Max) return check(false, Limit);
        Def &outer = p.defs[parent];
        Def d{};
        d.param = d.closure = No;
        d.parent = parent;
        d.name = name();
        check(outer.param == No && eat('=') && eat('|'));
        arguments(d, '|');
        check(d.argc == 1);
        body(d);
        check(eat(';'));
        outer.closure = p.ndefs;
        for (U i = 0; !error && i < outer.argc; ++i) {
            U key = outer.vars[i];
            if (same(key, d.vars[0])) continue;
            Cursor c{text, tokens, d.body, d.end};
            while (c.pos < c.end) {
                if (c.peek() == Name && same(key, c.pos)) {
                    if (d.argc >= 3) return check(false, Limit);
                    check(outer.args[i] < AdtBase && !same(key, d.name));
                    d.captures[d.argc - 1] = i;
                    d.vars[d.argc] = key;
                    d.args[d.argc++] = outer.args[i];
                    break;
                }
                c.advance();
            }
        }
        p.defs[p.ndefs++] = d;
    }
    __device__ void function(bool pub) {
        if (p.ndefs >= Max) return check(false, Limit);
        U index = p.ndefs++;
        Def d{};
        d.name = name();
        d.visible = pub;
        d.param = d.parent = d.closure = No;
        if (eat('<')) {
            d.param = type_name();
            check(!pub && eat(':') && take("Copy") && eat('>'));
        }
        check(eat('('));
        arguments(d, ')');
        if (error) return;
        for (U i = 0; i < index; ++i)
            check(p.defs[i].parent != No || !same(d.name, p.defs[i].name), Duplicate);
        if (pub) p.keys[p.nkeys++] = {index, Infer};
        p.defs[index] = d;
        check(eat('{'));
        if (take("let")) closure(index);
        Def &out = p.defs[index];
        out.body = pos;
        U level = 1;
        while (!error && level && peek() != End) {
            level += peek() == '{';
            level -= peek() == '}';
            advance();
        }
        check(!level);
        out.end = pos;
    }
    __device__ void collect() {
        skip();
        check(eat('#') && eat('!') && eat('[') && take("no_std") && eat(']'));
        while (!error && peek() != End) {
            U repr = 0;
            bool copy = false;
            while (!error && eat('#')) {
                check(eat('['));
                if (take("repr")) {
                    check(!repr && eat('('));
                    repr = take("u8") ? 1 : take("i8") ? 2 : take("C") ? 3 : 0;
                    check(repr);
                } else if (take("derive")) {
                    check(!copy && eat('(') && take("Clone") && eat(',') && take("Copy"));
                    copy = true;
                } else if (take("allow")) {
                    check(eat('(') && take("dead_code"));
                } else {
                    check(take("inline") && eat('(') && take("never"));
                }
                check(eat(')') && eat(']'));
            }
            bool pub = eat(Public);
            if (eat(Fn)) {
                check(!repr && !copy);
                function(pub);
            } else {
                adt(pub, repr, copy);
            }
        }
        check(p.nkeys != 0 && !error);
    }
};
__global__ void index_items(const U *request, const Token *tok, Program *p, Limits cap, Status *status) {
    const char *scope = (const char *)(request + 6);
    Reader c{{scope + 32, tok, 0, cap.bytes}, *p};
    c.collect();
    if (c.error || p->ndefs > cap.items)
        reject(status, 0, c.pos, c.error ? c.error : U(Limit));
}
} // namespace types
