#pragma once
#include "../whole-hir/compile.hpp"

// SRC1 has no token, symbol or item count. Launch bounds derive only from
// byte length. All counters are device-owned until final ELF publication.
namespace source {
using namespace hir;
constexpr U SourceMagic = 0x31435253;
constexpr U Nodes = 384, Depth = 96, NameWords = 36;
constexpr U FunctionWords = NameWords + 6 * Nodes;
enum Error : U { BadToken = 8, Syntax, Unknown, Duplicate, Overflow };
struct Token {
    U kind, len;
};
struct Entry {
    U name, begin, end, hidden;
};
struct Limits {
    U items, nodes, tree_words, bytes;
    size_t output;
    Limits() = default;
    explicit Limits(Header src) {
        bytes = src.items;
        if (!bytes || bytes > 256 * 1024 || !src.ops || src.ops > 63 || src.cgus || src.globals ||
            src.words != 6 + (bytes + src.ops + 3) / 4)
            fail("source framing");
        items = std::min(bytes / 8 + 1, 2048u);
        nodes = std::min(bytes * 2 + 16, 65536u);
        tree_words = prefix(items) + items * FunctionWords;
        output = 8192 + items * (4 * NameWords + 4096 + 128 + 256) +
                 size_t(capacity(nodes, items)) * (768 + 16 * 24 + 128);
    }
};
enum Kind : U {
    End = 256,
    Blank,
    Name,
    Number,
    Public,
    Fn,
    Arrow,
    Equal,
    NotEqual,
    LessEqual,
    GreaterEqual,
    AddEq,
    SubEq,
    MulEq,
    AndEq,
    OrEq,
    XorEq,
    PathSep,
    Invalid
};
__device__ inline bool digit(char c) { return c >= '0' && c <= '9'; }
__device__ inline bool alpha(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
}
__device__ inline bool blank(char c) { return c == ' ' || c == '\t' || c == '\r'; }
__device__ inline U pair_kind(char a, char b) {
    if (a == '-' && b == '>')
        return Arrow;
    if ((a == '&' && b == '&') || (a == '|' && b == '|') || (a == ':' && b == ':'))
        return Invalid;
    if (b != '=')
        return 0;
    switch (a) {
    case '=':
        return Equal;
    case '!':
        return NotEqual;
    case '<':
        return LessEqual;
    case '>':
        return GreaterEqual;
    case '+':
        return AddEq;
    case '-':
        return SubEq;
    case '*':
        return MulEq;
    case '&':
        return AndEq;
    case '|':
        return OrEq;
    case '^':
        return XorEq;
    default:
        return 0;
    }
}
// No multiline tokens in this subset. Each line leader owns its byte
// interval up to and including LF. Non-token bytes never become indices.
__global__ void lex_lines(const char *s, U n, Token *tokens, bool typed = false) {
    U i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i >= n || (i && s[i - 1] != '\n'))
        return;
    while (i < n) {
        U start = i;
        char c = s[i++], next = i < n ? s[i] : 0;
        U k = static_cast<unsigned char>(c);
        if (c == '\n') {
            tokens[start] = {Blank, 1};
            return;
        }
        if (blank(c)) {
            while (i < n && blank(s[i]))
                ++i;
            k = Blank;
        } else if (c == '/' && next == '/') {
            k = Blank;
            if (i + 1 < n &&
                (s[i + 1] == '!' || (s[i + 1] == '/' && (i + 2 >= n || s[i + 2] != '/'))))
                k = Invalid;
            while (i < n && s[i] != '\n') {
                if (static_cast<unsigned char>(s[i]) >= 128 || !s[i])
                    k = Invalid;
                ++i;
            }
        } else if (alpha(c) || digit(c)) {
            while (i < n && (alpha(s[i]) || digit(s[i])))
                ++i;
            k = digit(c) ? Number : Name;
            if (k == Name && i - start > 63)
                k = Invalid;
            if (i - start == 2 && c == 'f' && next == 'n')
                k = Fn;
            if (i - start == 3 && c == 'p' && next == 'u' && s[start + 2] == 'b')
                k = Public;
        } else if (typed && c == ':' && next == ':') {
            k = PathSep;
            ++i;
        } else if (U pair = pair_kind(c, next)) {
            k = pair;
            ++i;
        } else if (!c || k >= 128 || c == '/' || (!typed && (c == '!' || c == '#')) || c == '"')
            k = Invalid;
        tokens[start] = {k, i - start};
    }
}
struct Cursor {
    const char *text;
    const Token *tokens;
    U pos, end;
    __device__ U peek() const { return pos < end ? tokens[pos].kind : End; }
    __device__ void skip() {
        while (peek() == Blank)
            pos += tokens[pos].len;
    }
    __device__ void advance() {
        if (pos < end)
            pos += tokens[pos].len;
        skip();
    }
    __device__ bool eat(U kind) {
        if (peek() != kind)
            return false;
        advance();
        return true;
    }
    __device__ bool is(const char *word) const {
        if (peek() != Name)
            return false;
        U len = tokens[pos].len;
        for (U j = 0; j < len; j++)
            if (!word[j] || word[j] != text[pos + j])
                return false;
        return !word[len];
    }
    __device__ bool take(const char *word) {
        if (!is(word))
            return false;
        advance();
        return true;
    }
    __device__ bool same(U a, U b) const {
        if (tokens[a].len != tokens[b].len)
            return false;
        for (U j = 0; j < tokens[a].len; ++j)
            if (text[a + j] != text[b + j])
                return false;
        return true;
    }
    __device__ bool ident() const {
        if (peek() != Name)
            return false;
        constexpr const char *reserved =
            "_ as break const continue crate else enum extern false fn for if impl in let loop "
            "match mod move mut pub ref return self Self static struct super trait true type "
            "unsafe use where while async await dyn abstract become box do final macro override "
            "priv typeof unsized virtual yield try union ";
        U len = tokens[pos].len;
        for (U i = 0; reserved[i]; ++i) {
            U j = 0;
            while (reserved[i + j] != ' ')
                ++j;
            if (j == len) {
                U k = 0;
                while (k < j && text[pos + k] == reserved[i + k])
                    ++k;
                if (k == j)
                    return false;
            }
            i += j;
        }
        return true;
    }
};
__device__ inline void reject(Status *error, U fn, U offset, U code) {
    atomicMin(error, (Status(fn) << 32) | (Status(offset) << 8) | code);
}
// Two ordered compactions. First find declaration keywords at token starts,
// then keep one position per function. This avoids walking every intervening
// token on one lane. No nested fn, visibility modifiers or macros are allowed.
constexpr U Threads = 256;
template <class Predicate> __device__ U compact(U n, U *positions, U limit, Predicate select) {
#ifdef FLAT_SOURCE_CPU
    U count = 0;
    for (U i = 0; i < n; ++i) {
        if (!select(i)) continue;
        if (count == limit) return limit + 1;
        positions[count++] = i;
    }
    return count;
#else
    __shared__ U warps[Threads / 32];
    U lane = threadIdx.x % 32, warp = threadIdx.x / 32, count = 0;
    for (U first = 0; first < n; first += Threads) {
        U i = first + threadIdx.x;
        bool keep = i < n && select(i);
        U bits = __ballot_sync(~0u, keep);
        if (!lane)
            warps[warp] = __popc(bits);
        __syncthreads();
        U target = count + __popc(bits & ((1u << lane) - 1));
        for (U j = 0; j < Threads / 32; ++j) {
            if (j < warp)
                target += warps[j];
            count += warps[j];
        }
        if (keep && target < limit)
            positions[target] = i;
        __syncthreads();
        if (count > limit)
            break;
    }
    return count;
#endif
}
__global__ void catalog(const U *request, const Token *tokens, Entry *entries, U *tree, Limits cap,
                        Status *status) {
    __shared__ U marks[4096], starts[2048];
    const char *crate = (const char *)(request + 6);
    U len = request[3];
    for (U i = threadIdx.x; i < len; i += blockDim.x)
        if (!alpha(crate[i]) && !digit(crate[i]))
            reject(status, 0, 0, Syntax);
    U total = compact(cap.bytes, marks, 4096, [&](U i) {
        U k = tokens[i].kind;
        return k == Public || k == Fn;
    });
    if (!total || total > 4096) {
        if (!threadIdx.x)
            reject(status, 0, 0, total ? U(Limit) : U(Syntax));
        return;
    }
    U count = compact(total, starts, cap.items, [&](U i) { return tokens[marks[i]].kind == Fn; });
    if (!count || count > cap.items) {
        if (!threadIdx.x)
            reject(status, 0, 0, count ? U(Limit) : U(Syntax));
        return;
    }
    auto public_at = [&](U j) { return j && tokens[marks[j - 1]].kind == Public; };
    auto start = [&](U i) {
        U j = starts[i];
        return marks[j - public_at(j)];
    };
    bool bad = false;
    for (U i = threadIdx.x; i < count; i += blockDim.x) {
        U begin = start(i), end = i + 1 < count ? start(i + 1) : cap.bytes;
        Cursor c{crate + len, tokens, i ? begin : 0, end};
        c.skip();
        if (c.pos != begin) {
            reject(status, i, c.pos, Syntax);
            bad = true;
            continue;
        }
        bool pub = c.eat(Public);
        if (!c.eat(Fn) || c.peek() != Name) {
            reject(status, i, c.pos, Syntax);
            bad = true;
            continue;
        }
        U name = c.pos;
        c.advance();
        entries[i] = {name, c.pos, end, pub ? 0u : 2u};
    }
    if (!__syncthreads_or(bad) && !threadIdx.x)
        *reinterpret_cast<Header *>(tree) = {hir::Magic, cap.tree_words, count, 0, 0, 0};
}
} // namespace source
