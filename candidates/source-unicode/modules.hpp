#pragma once
#include "../whole-source/lex.hpp"

namespace bundle {
using namespace source;
constexpr U Magic = 0x34435253, MaxFiles = 8, MaxItems = 24, MaxOps = 96, MaxRows = 2048;
constexpr U ItemWords = 48 + 22 * MaxOps, DataWords = MaxRows * 2 + 4;
constexpr U DataBase = 6 + MaxItems * (12 + ItemWords), Words = DataBase + 4 * DataWords;
enum Kind4 : U { Char = 512, String, Both, Either };
struct File {
    U name, len, start, end;
};
struct Def {
    U name, start, end, arg, other, width;
};
struct Catalog {
    File files[MaxFiles];
    U n, flags, mask, trait, constant, version[3], module, nested;
    U methods, searches, wrappers, tables;
    Def defs[MaxItems];
    U count;
};
__device__ U word(const char *s) {
    U v = 0;
    for (U i = 0; i < 4; i++)
        v |= U((unsigned char)s[i]) << (8 * i);
    return v;
}
__global__ void frame(const char *s, U n, Catalog *p, Status *error) {
    if (n < 8)
        return reject(error, 0, 0, Syntax);
    p->n = word(s);
    p->flags = word(s + 4);
    if (p->n < 3 || p->n > MaxFiles || p->flags > 1)
        return reject(error, 0, 0, Syntax);
    U at = 8;
    for (U i = 0; i < p->n; ++i) {
        if (at + 8 > n)
            return reject(error, 0, at, Syntax);
        U len = word(s + at), bytes = word(s + at + 4);
        at += 8;
        if (!len || len > 63 || !bytes || len > n - at || bytes > n - at - len)
            return reject(error, 0, at, Syntax);
        for (U j = 0; j < len; ++j)
            if (!alpha(s[at+j]) && !(j && digit(s[at+j])))
                return reject(error, 0, at+j, Syntax);
        for (U j = 0; j < i; ++j) {
            auto prior = p->files[j];
            bool duplicate = prior.len == len;
            for (U k = 0; duplicate && k < len; ++k)
                duplicate = s[prior.name+k] == s[at+k];
            if (duplicate) return reject(error, 0, at, Duplicate);
        }
        p->files[i] = {at, len, at + len, at + len + bytes};
        at += len + bytes;
    }
    if (at != n)
        reject(error, 0, at, Syntax);
}

// One lane per line, including doc comments and escaped scalar literals.
__global__ void lex_files(const char *s, U n, Token *tokens, Catalog *p, Status *error) {
    U i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i >= n || *error != ~0ull)
        return;
    U end = 0;
    for (U j = 0; j < p->n; ++j) {
        auto f = p->files[j];
        if (i >= f.start && i < f.end && (i == f.start || s[i - 1] == '\n'))
            end = f.end;
    }
    while (i < end) {
        U start = i;
        char c = s[i++], next = i < end ? s[i] : 0;
        U k = (unsigned char)c;
        if (c == '\n') {
            tokens[start] = {Blank, 1};
            return;
        }
        if (blank(c))
            k = Blank;
        else if (c == '/' && next == '/') {
            while (i < end && s[i] != '\n')
                ++i;
            k = Blank;
        } else if (c == 39 || c == '"') {
            while (i < end && s[i] != c && s[i] != '\n')
                ++i;
            k = Invalid;
            if (i < end && s[i] == c) {
                ++i;
                k = c == 39 ? Char : String;
            }
        } else if (alpha(c) || digit(c)) {
            while (i < end && (alpha(s[i]) || digit(s[i])))
                ++i;
            k = i - start > 63 ? Invalid : digit(c) ? Number : Name;
        } else if (c == ':' && next == ':') {
            k = PathSep;
            ++i;
        } else if (c == '&' && next == '&') {
            k = Both;
            ++i;
        } else if (c == '|' && next == '|') {
            k = Either;
            ++i;
        } else if (U pair = pair_kind(c, next)) {
            k = pair;
            ++i;
        }
        tokens[start] = {k, i - start};
    }
}

// Optional compact token order built by the indexed schedule. Only square
// delimiters need reverse lookup. Positions always refer to the raw bundle.
struct TokenIndex {
    U *positions, *squareRank, *squares, *wordRank;
    __device__ U rank(U pos) const { return wordRank[squareRank[pos]]; }
    __device__ U entries(const Def &d) const {
        U words = rank(d.end) - rank(d.start) - 1;
        U stride = d.width == 8 ? 6 : 2;
        return (words + stride - 1) / stride;
    }
};

struct Read : Cursor {
    Status *error;
    bool ok = true;
#ifdef GRAPH_IDENTIFIERS
    const U *identifier = nullptr;
    __device__ bool ident() const {
        return identifier ? peek() == Name && identifier[pos] : Cursor::ident();
    }
#endif
    __device__ bool check(bool valid) {
        if (!valid && ok) {
            reject(error, 0, pos, Syntax);
            ok = false;
            pos = end;
        }
        return valid;
    }
    __device__ void need(U k) { check(eat(k)); }
    __device__ void need(const char *s) { check(take(s)); }
    __device__ U name() {
        U a = pos;
        if (check(ident()))
            advance();
        return a;
    }
    __device__ void match(U a) {
        if (check(peek() == Name && same(a, pos)))
            advance();
    }
    __device__ U number() {
        U v = 0;
        if (!check(peek() == Number))
            return 0;
        for (U i = 0; i < tokens[pos].len; ++i) {
            U d = text[pos + i] - '0';
            if (!check(d <= 9 && v <= (~0u - d) / 10))
                return 0;
            v = v * 10 + d;
        }
        advance();
        return v;
    }
    __device__ U literal() {
        if (!check(peek() == Char))
            return 0;
        auto s = text + pos + 1;
        U n = tokens[pos].len - 2, v = 0;
        if (n == 1 && U(s[0]) < 128)
            v = s[0];
        else {
            if (!check(n >= 4 && s[0] == 92))
                return 0;
            U j = 2;
            if (s[1] == 'u') {
                if (!check(n >= 5 && n <= 10 && s[2] == '{' && s[n - 1] == '}'))
                    return 0;
                j++;
                n--;
            } else if (!check(s[1] == 'x' && n == 4))
                return 0;
            for (; j < n; ++j) {
                char c = s[j];
                U d = digit(c) ? c - '0' : (c | 32) - 'a' + 10;
                if (!check(d < 16 && (digit(c) || (c | 32) >= 'a')))
                    return 0;
                v = v * 16 + d;
            }
            if (!check(v <= 0x10ffff && !(0xd800 <= v && v <= 0xdfff) && (s[1] != 'x' || v < 128)))
                return 0;
        }
        advance();
        return v;
    }
    __device__ U group(U open, U close) {
        need(open);
        U depth = 1;
        while (pos < end) {
            if (peek() == close && !--depth) {
                U last = pos;
                advance();
                return last;
            }
            if (peek() == open)
                ++depth;
            advance();
        }
        check(false);
        return end;
    }
    __device__ U slice() {
        need('&');
        need('[');
        bool tuple = eat('(');
        need("char");
        if (tuple) {
            need(',');
            need("char");
            need(')');
        }
        need(']');
        return tuple ? 8 : 4;
    }
    __device__ void signature(Def &d) {
        need("fn");
        d.name = name();
        need('(');
        need("self");
        need(')');
        need(Arrow);
        need("bool");
    }
    __device__ void root(Catalog &p) {
        skip();
        bool nostd = false;
        while (peek() == '#' && pos + 1 < end && text[pos + 1] == '!' && eat('#')) {
            need('!');
            need('[');
            if (take("no_std"))
                nostd = true;
            else if (take("cfg_attr")) {
                // Only this frozen, disabled bench feature is supported.
                need('(');
                need("feature");
                need('=');
                if (!check(peek() == String && tokens[pos].len == 7))
                    return;
                for (U k = 0; k < 5; k++)
                    if (!check(text[pos + 1 + k] == "bench"[k]))
                        return;
                advance();
                need(',');
                need("feature");
                need('(');
                need("test");
                need(',');
                need("unicode_internals");
                need(')');
                need(')');
            } else {
                check(is("forbid") || is("deny") || is("doc"));
                advance();
                group('(', ')');
            }
            need(']');
        }
        check(nostd);
        // Only the frozen feature set is supported. Exclude cfg(test) and
        // cfg(feature="bench") items before any module lookup.
        while (eat('#')) {
            need('[');
            need("cfg");
            need('(');
            if (take("feature")) {
                need('=');
                if (!check(peek() == String && tokens[pos].len == 7))
                    return;
                for (U k = 0; k < 5; k++)
                    if (!check(text[pos + 1 + k] == "bench"[k]))
                        return;
                advance();
            } else
                need("test");
            need(')');
            need(']');
            if (eat('#'))
                group('[', ']');
            if (take("extern"))
                need("crate");
            else
                need("mod");
            name();
            need(';');
        }
        need("use");
        U module = name();
        need(PathSep);
        p.nested = name();
        need(';');
        need("pub");
        need("use");
        match(module);
        need(PathSep);
        p.constant = name();
        need(';');
        need("mod");
        match(module);
        need(';');
        if (!ok)
            return;
        for (U i = 1; i + 1 < p.n; i++) {
            File f = p.files[i];
            bool equal = tokens[module].len == f.len;
            for (U k = 0; equal && k < f.len; ++k)
                equal = text[module + k] == text[f.name + k];
            if (equal) {
                check(!p.module);
                p.module = i;
            }
        }
        check(p.module != 0);
        p.mask = 1 | (1 << p.module) | (1 << (p.n - 1));
        if (eat('#')) {
            need('[');
            need("cfg");
            need('(');
            need("test");
            need(')');
            need(']');
            need("mod");
            name();
            need(';');
        }
        need("pub");
        need("trait");
        p.trait = name();
        need('{');
        while (is("fn")) {
            if (!check(p.methods < 4))
                return;
            auto &d = p.defs[p.methods++];
            signature(d);
            for (U j = 0; ok && j + 1 < p.methods; ++j)
                check(!same(d.name, p.defs[j].name));
            need(';');
        }
        check(p.methods > 0);
        need('}');
        need("impl");
        match(p.trait);
        need("for");
        need("char");
        need('{');
        for (U i = 0; i < p.methods && ok; i++) {
            if (eat('#')) {
                need('[');
                need("inline");
                need(']');
            }
            Def d{};
            signature(d);
            check(ok && same(d.name, p.defs[i].name));
            d.start = pos;
            d.end = group('{', '}');
            p.defs[i] = d;
        }
        need('}');
        check(pos == end);
    }
    __device__ void module(Catalog &p, const TokenIndex *index = nullptr) {
        skip();
        if (eat('#')) {
            need('!');
            need('[');
            need("allow");
            group('(', ')');
            need(']');
        }
        need("pub");
        need("const");
        match(p.constant);
        need(':');
        need('(');
        need("u64");
        need(',');
        need("u64");
        need(',');
        need("u64");
        need(')');
        need('=');
        need('(');
        for (U j = 0; j < 3; j++) {
            if (j)
                need(',');
            p.version[j] = number();
        }
        need(')');
        need(';');
        while (is("fn")) {
            if (!check(p.searches < 4))
                return;
            Def &d = p.defs[p.methods + p.searches++];
            need("fn");
            d.name = name();
            for (U j = 0; ok && j + 1 < p.searches; ++j)
                check(!same(d.name, p.defs[p.methods+j].name));
            if (ok) check(!same(d.name, p.constant));
            need('(');
            d.arg = name();
            need(':');
            need("char");
            need(',');
            d.other = name();
            if (ok) check(!same(d.arg, d.other));
            need(':');
            d.width = slice();
            need(')');
            need(Arrow);
            need("bool");
            d.start = pos;
            d.end = group('{', '}');
        }
        need("pub");
        need("mod");
        match(p.nested);
        need('{');
        U w = p.methods + p.searches;
        while (pos < end && peek() != '}') {
            if (!check(is("static") ? p.tables < 4 : p.wrappers < 4))
                return;
            if (take("static")) {
                auto &d = p.defs[w + 4 + p.tables++];
                d.name = name();
                need(':');
                d.width = slice();
                need('=');
                need('&');
                d.start = pos;
                // A flat literal array has no nested brackets. Preserve
                // balanced group diagnostics on malformed or nested input.
                U next = index && peek() == '[' ? index->squares[index->squareRank[pos]+1] : end;
                if (next < end && tokens[next].kind == ']') {
                    d.end = pos = next;
                    advance();
                } else {
                    d.end = group('[', ']');
                }
                need(';');
            } else {
                auto &d = p.defs[w + p.wrappers++];
                need("pub");
                need("fn");
                d.name = name();
                need('(');
                d.arg = name();
                need(':');
                need("char");
                need(')');
                need(Arrow);
                need("bool");
                d.start = pos;
                d.end = group('{', '}');
            }
        }
        need('}');
        check(pos == end && p.tables && p.wrappers && p.searches);
        if (!ok) return;
        for (U j = 0; j < p.tables; j++)
            p.defs[w + p.wrappers + j] = p.defs[w + 4 + j];
        for (U j = 0; j < p.wrappers + p.tables; ++j)
            for (U k = 0; ok && k < j; ++k)
                check(!same(p.defs[w+j].name, p.defs[w+k].name));
        p.count = w + p.wrappers + 2 * p.tables + 2 * p.searches;
        check(p.count <= MaxItems);
    }
};
__device__ void resolve_one(const char *s, Token *t, Catalog *p, Status *error,
                            const TokenIndex *index = nullptr) {
    if (*error != ~0ull)
        return;
    auto f = p->files[0];
    Read r{{s, t, f.start, f.end}, error};
#ifdef GRAPH_IDENTIFIERS
    if (index)
        r.identifier = index->squareRank;
#endif
    r.root(*p);
    if (!r.ok)
        return;
    f = p->files[p->module];
    r.pos = f.start;
    r.end = f.end;
    r.module(*p, index);
    if (!r.ok) p->count = 0;
}
__global__ void resolve_modules(const char *s, Token *t, Catalog *p, Status *error) {
    resolve_one(s, t, p, error);
}
} // namespace bundle
