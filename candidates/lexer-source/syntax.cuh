#pragma once
#include <cstdint>

// All tables except Source are produced after the upload. A token reference is
// one-based. Zero is reserved for an absent edge. File offsets are byte offsets.
namespace syntax {
using U = uint32_t;
using Wide = unsigned long long;
constexpr U MaxBytes = 65536, MaxBodies = 256, Tile = 256, Files = 3;
constexpr U MaxTokens = MaxBytes + 8;
#ifdef __CUDACC__
#define DEVICE __device__ inline
#else
#define DEVICE inline
#endif
enum Kind : U {
    Name = 256,
    Number,
    Lifetime,
    Literal,
    String,
    Both,
    Either,
    Path,
    MatchArrow,
    Arrow,
    Equality,
    Assignment,
    Range,
    Compare
};
enum Failure : U {
    BadLexeme = 1,
    Delimiter,
    UnsupportedItem,
    Overflow,
    UnknownModule,
    MissingImport,
    UnavailableDerive,
    DuplicateBorrow,
    SharedBorrow,
    EscapingLocal,
    WrongFieldType
};
enum OwnerKind : U { Function = 1, Constant, Closure, Method, Generated };
enum Role : U {
    Parameter = 1,
    Local,
    Pattern,
    Reference,
    Capture,
    Call,
    Branch,
    Return,
    Shared,
    Mutable,
    TypeLifetime,
    Macro,
    Import,
    Field
};
struct Source {
    U start[Files + 1];
    char bytes[MaxBytes];
    DEVICE U file(U i) const { return U(i >= start[1]) + U(i >= start[2]); }
};
struct Token {
    U at, len, kind, depth;
};
struct Link {
    U parent, mate;
};
struct Node {
    U body, role, binding, scope;
};
struct Body {
    U kind, first, last, symbol, value, params, receiver;
    U file, lo, hi, parent, ordinal, symbol_at, symbol_len;
    U bindings, captures, branches, lifetimes, patterns, loans, macro_calls, edges, fingerprint;
};
struct Result {
    Wide error;
    U tokens, bodies;
    Body body[MaxBodies + 1];
    U reserved;
};
struct Rank {
    int count, level;
};
#ifdef GRAPH_OWNER_POOL
#include "../graph-owners/pool.cuh"
#endif
struct Arena {
    Result out;
    Token raw[MaxBytes], tokens[MaxTokens];
    Rank rank[MaxBytes], totals[MaxBytes / Tile];
    Link links[MaxTokens];
#ifdef GRAPH_OWNER_POOL
    OwnerPool pending;
#else
    Body pending[MaxTokens];
#endif
    U hidden[MaxTokens];
    U stop;
    Node nodes[MaxTokens];
    U resolved[MaxTokens];
    U floor[MaxBytes / 32];
    DEVICE bool hasOwner(U token) const {
#ifdef GRAPH_OWNER_POOL
        return pending.contains(token);
#else
        return pending[token].kind != 0;
#endif
    }
};
DEVICE bool alpha(char c) { return ('a' <= c && c <= 'z') || ('A' <= c && c <= 'Z') || c == '_'; }
DEVICE bool digit(char c) { return c >= '0' && c <= '9'; }
DEVICE bool open(U k) { return k == '(' || k == '{' || k == '['; }
DEVICE bool close(U k) { return k == ')' || k == '}' || k == ']'; }
DEVICE Rank add(Rank a, Rank b) { return {a.count + b.count, a.level + b.level}; }
DEVICE Rank weight(Token t) { return {int(t.kind != 0), int(open(t.kind)) - int(close(t.kind))}; }
DEVICE void reject(Result &out, U at, U reason) {
    Wide error = (Wide(at) << 32) | reason;
#ifdef __CUDACC__
    atomicMin(&out.error, error);
#else
    if (error < out.error)
        out.error = error;
#endif
}
DEVICE U pair(char a, char b) {
    if (a == '&' && b == '&')
        return Both;
    if (a == '|' && b == '|')
        return Either;
    if (a == ':' && b == ':')
        return Path;
    if (a == '=' && b == '>')
        return MatchArrow;
    if (a == '-' && b == '>')
        return Arrow;
    if (a == '.' && b == '.')
        return Range;
    if (b != '=')
        return 0;
    if (a == '=' || a == '!')
        return Equality;
    if (a == '<' || a == '>')
        return Compare;
    if (a == '+' || a == '-' || a == '*' || a == '/' || a == '%' || a == '|' || a == '&' || a == '^')
        return Assignment;
    return 0;
}

// Bounded ASCII Rust input. Each line is read by one lane. Reject unsupported
// multi-line comments and quoted forms instead of guessing their end.
DEVICE void lex(const Source &src, Arena &a, U i) {
    U file = src.file(i);
    if (i != src.start[file] && src.bytes[i - 1] != '\n')
        return;
    U n = src.start[file + 1];
    auto s = src.bytes;
    while (i < n) {
        U at = i;
        char c = s[i++], next = i < n ? s[i] : 0;
        if (c == '\n' || (c == '/' && next == '/'))
            return;
        if (c == ' ' || c == '\r' || c == '\t')
            continue;
        if (c < 32 || (c == '/' && next == '*') || (c == 'r' && (next == '"' || next == '#')))
            return reject(a.out, at, BadLexeme);
        U k = static_cast<unsigned char>(c);
        if (c == '\'' && alpha(next) && (i + 1 >= n || s[i + 1] != '\'')) {
            while (i < n && (alpha(s[i]) || digit(s[i])))
                ++i;
            k = Lifetime;
        } else if (c == '\'' || c == '"' || (c == 'b' && next == '\'')) {
            if (c == 'b')
                c = s[i++];
            bool done = false;
            while (i < n && s[i] != '\n') {
                char v = s[i++];
                if (v == c) {
                    done = true;
                    break;
                }
                if (v == '\\') {
                    if (i == n || s[i] == '\n')
                        break;
                    ++i;
                }
            }
            if (!done)
                return reject(a.out, at, BadLexeme);
            k = c == '"' ? String : Literal;
        } else if (alpha(c) || digit(c)) {
            while (i < n && (alpha(s[i]) || digit(s[i])))
                ++i;
            k = alpha(c) ? Name : Number;
        } else if (U p = pair(c, next)) {
            k = p;
            ++i;
            if (k == Range && i < n && s[i] == '=')
                ++i;
        }
        a.raw[at] = {at, i - at, k, 0};
    }
}
DEVICE void scatter(Arena &a, U i, Rank before) {
    auto t = a.raw[i];
    if (!t.kind)
        return;
    t.depth = U(before.level - int(close(t.kind)));
    a.tokens[before.count + 1] = t;
}
struct View {
    const Source &src;
    Arena &a;
    DEVICE U n() const { return a.out.tokens; }
    DEVICE U kind(U i) const { return i <= n() ? a.tokens[i].kind : 0; }
    DEVICE U at(U i) const { return i <= n() ? a.tokens[i].at : src.start[Files]; }
    DEVICE U file(U i) const { return src.file(at(i)); }
    DEVICE U parent(U i) const { return i <= n() ? a.links[i].parent : 0; }
    DEVICE U mate(U i) const { return i <= n() ? a.links[i].mate : 0; }
    DEVICE bool word(U i, const char *s) const {
        if (!i || i > n())
            return false;
        Token t = a.tokens[i];
        for (U j = 0; j < t.len; ++j)
            if (!s[j] || src.bytes[t.at + j] != s[j])
                return false;
        return s[t.len] == 0;
    }
    DEVICE bool equal(U i, U j) const {
        if (!i || !j || i > n() || j > n())
            return false;
        auto x = a.tokens[i], y = a.tokens[j];
        if (x.len != y.len)
            return false;
        for (U p = 0; p < x.len; ++p)
            if (src.bytes[x.at + p] != src.bytes[y.at + p])
                return false;
        return true;
    }
    DEVICE void error(U i, U reason) const { reject(a.out, at(i), reason); }
    DEVICE void link(U i, bool tiles = false) const {
        if (i > n())
            return;
        U f = file(i), k = kind(i), d = a.tokens[i].depth;
        if (d > 256)
            return error(i, Delimiter);
        Link result{};
        if (d || close(k)) {
            for (U j = i - 1; j && file(j) == f; --j) {
                if (tiles && j % 32 == 0 && a.floor[(j - 1) / 32] > d) {
                    j -= 31;
                    continue;
                }
                if (!open(kind(j)))
                    continue;
                U level = a.tokens[j].depth;
                if (level == d && close(k) && !result.mate)
                    result.mate = j;
                if (level < d) {
                    result.parent = j;
                    break;
                }
                if (!d && result.mate)
                    break;
            }
            if ((d && !result.parent) || (close(k) && !result.mate))
                return error(i, Delimiter);
        }
        if (open(k)) {
            U j = i + 1;
            while (j <= n() && file(j) == f && a.tokens[j].depth > d) {
                if (tiles && j % 32 == 1 && a.floor[(j - 1) / 32] > d)
                    j += 32;
                else
                    ++j;
            }
            if (j > n() || file(j) != f || kind(j) != k + (k == '(' ? 1 : 2))
                return error(i, Delimiter);
            result.mate = j;
        }
        a.links[i] = result;
    }
};
} // namespace syntax
