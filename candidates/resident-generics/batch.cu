// Trusted QIN4 from the pinned driver. One concatenated immutable input, one
// terminal vector. All offsets are crate-local except the arena base.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <vector>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#define HD __host__ __device__
#define CUDA(call)                                                                                 \
    do {                                                                                           \
        auto err = (call);                                                                         \
        if (err != cudaSuccess) {                                                                  \
            fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(err));                           \
            exit(2);                                                                               \
        }                                                                                          \
    } while (0)
#else
#include <omp.h>
#define HD
#endif
using U = uint32_t;
using Words = std::vector<U>;
static void check(bool ok) {
    if (!ok) {
        fprintf(stderr, "invalid batch\n");
        exit(2);
    }
}
constexpr U None = ~0u, Width = 128, Rounds = 16;
struct Layout {
    U start, base, n, nodes, operands, edges, strings, decl;
};
struct Batch {
    Layout crates[4];
    U size = 0, maxN = 0, count = 0;
};
static void append(Batch &batch, Words &raw, const char *path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    auto bytes = in.tellg();
    check(bytes >= 44 && bytes <= 64 * 1024 * 1024 && bytes % 4 == 0 && batch.count < 4);
    U start = raw.size(), words = bytes / 4;
    raw.resize(start + words);
    auto h = raw.data() + start;
    check(bool(in.seekg(0).read(reinterpret_cast<char *>(h), bytes)));
    check(h[0] == 0x344e4951 && h[3] && h[4] && h[7] && h[7] < bytes);
    U at = 11;
    auto take = [&](U n, U width) {
        check(n <= (words - at) / width);
        U old = at;
        at += n * width;
        return old;
    };
    Layout l{start, batch.size, h[3]};
    take(h[1], 5);
    take(h[2], 5);
    l.nodes = take(l.n, 16);
    take(h[4], 7);
    take(h[5], 3);
    take(h[6], 3);
    take(h[8], 4);
    l.operands = take(l.n, 5);
    l.edges = take(h[9], 1);
    take(h[10], 7);
    l.strings = take((h[7] + 3) / 4, 1);
    U candidates = h[take(1, 1)];
    l.decl = take(l.n, 4);
    take(candidates, 9);
    check(at == words);
    batch.crates[batch.count++] = l;
    batch.size += l.n;
    batch.maxN = std::max(batch.maxN, l.n);
}
HD bool equal(const char *a, const char *b) {
    while (*a && *a == *b) {
        ++a;
        ++b;
    }
    return *a == *b;
}
HD bool prefix(const char *s, const char *p) {
    while (*p)
        if (*p++ != *s++)
            return false;
    return true;
}
enum : U {
    Bool = 1,
    Char,
    Str,
    Never,
    Usize,
    Isize,
    U8,
    U16,
    U32,
    U64,
    U128,
    I8,
    I16,
    I32,
    I64,
    I128,
    F32,
    F64,
    Tuple = 256,
    Param = 1 << 20,
    Adt = 2 << 20
};
HD U primitive(const char *s) {
    if (equal(s, "PrimTy(Bool)"))
        return Bool;
    if (equal(s, "PrimTy(Char)"))
        return Char;
    if (equal(s, "PrimTy(Str)"))
        return Str;
#define SCALAR(class_, name, code)                                                                 \
    if (equal(s, "PrimTy(" #class_ "(" #name "))"))                                                \
    return code
    SCALAR(Uint, usize, Usize);
    SCALAR(Int, isize, Isize);
    SCALAR(Uint, u8, U8);
    SCALAR(Uint, u16, U16);
    SCALAR(Uint, u32, U32);
    SCALAR(Uint, u64, U64);
    SCALAR(Uint, u128, U128);
    SCALAR(Int, i8, I8);
    SCALAR(Int, i16, I16);
    SCALAR(Int, i32, I32);
    SCALAR(Int, i64, I64);
    SCALAR(Int, i128, I128);
    SCALAR(Float, f32, F32);
    SCALAR(Float, f64, F64);
#undef SCALAR
    return 0;
}
enum Operation : U { Constant, Copy, Shared, Mutable, Deref, Join, Arithmetic, Negate, Tail };
struct Rule {
    U op, x, y;
};
static_assert(sizeof(Rule) == 3 * sizeof(U));
struct Memory {
    U *raw, *defs, *binding, *a, *b, *result;
    Rule *rule;
};
struct Crate {
    const U *h;
    Layout l;
    U *defs, *binding;
    HD const char *str(U off) const { return reinterpret_cast<const char *>(h + l.strings) + off; }
    HD const U *node(U i) const { return h + l.nodes + i * 16; }
    HD const U *args(U i) const { return h + l.operands + i * 5; }
    HD const U *children(U i) const { return h + l.edges + args(i)[0]; }
    HD bool kind(U i, const char *s) const { return equal(str(node(i)[6]), s); }
    HD bool tag(U i, const char *s) const { return equal(str(node(i)[7]), s); }
    HD void bind(U p, U t) {
        if (kind(p, "Pat") && tag(p, "Binding") && args(p)[2] <= 2 && args(p)[2])
            binding[p] = t + 1;
    }
    HD void index(U i) {
        auto d = h + l.decl + 4 * i;
        auto a = args(i), e = children(i);
        if (d[0] < l.n && d[0] < Param) {
            auto k = str(d[3]);
            if (kind(i, "Item") && prefix(k, "Impl {") && node(i)[9] < l.n)
                defs[d[0]] = 0x80000000u | node(i)[9];
            if (equal(k, "TyParam"))
                defs[d[0]] = Param + d[0];
            if (equal(k, "Struct") || equal(k, "Enum"))
                defs[d[0]] = Adt + d[0];
            if (equal(k, "Fn") || equal(k, "AssocFn")) {
                for (U j = 0; j + 1 < a[1] && kind(e[j], "Pat") && kind(e[j + 1], "Ty"); j += 2)
                    bind(e[j], e[j + 1]);
            }
        }
        if (kind(i, "Stmt") && tag(i, "Let") && a[1] >= 2)
            bind(e[0], e[a[1] - 1]);
    }
    HD Rule lower(U i) const {
        auto n = node(i), a = args(i), e = children(i);
        auto op = str(n[7]), value = str(n[8]);
        Rule unknown{};
        if (binding[i])
            return {Copy, binding[i] - 1};
        if ((kind(i, "Ty") && equal(op, "Path")) || (kind(i, "Expr") && equal(op, "Struct"))) {
            if (n[10] == 4 && !n[11] && n[12] < l.n && (defs[n[12]] >> 31))
                return {Copy, defs[n[12]] & 0x7fffffffu};
            if (n[10] == 1 && !n[11] && n[12] < l.n && !(defs[n[12]] >> 31))
                return {Constant, defs[n[12]]};
        }
        if (kind(i, "Ty")) {
            if (equal(op, "Path")) {
                if (n[10] == 6)
                    return {Constant, primitive(str(n[12]))};
            }
            if (equal(op, "Tup"))
                return {Constant, Tuple + a[1]};
            if (equal(op, "Never"))
                return {Constant, Never};
            if (equal(op, "Ref") && a[1] == 2)
                return {a[2] == 2 ? Mutable : Shared, e[1]};
        }
        if (!kind(i, "Expr"))
            return unknown;
        if (equal(op, "Path") && n[10] == 2)
            return {Copy, n[12]};
        if (equal(op, "Tup"))
            return {Constant, Tuple + a[1]};
        if (equal(op, "Lit")) {
            if (a[2] == 1 || a[2] == 2)
                return {Constant, a[2]};
            if (a[2] == 3 || a[2] == 4)
                return {Constant, a[2] == 3 ? U32 : U64};
            if (prefix(value, "Str("))
                return {Constant, Str | (1u << 24)};
            if (prefix(value, "Byte("))
                return {Constant, U8};
        }
        if (equal(op, "Cast") && a[1] == 2)
            return {Copy, e[1]};
        if (equal(op, "AddrOf") && a[1] == 1)
            return {a[2] == 2 ? Mutable : Shared, e[0]};
        if (equal(op, "DropTemps") && a[1] == 1)
            return {Copy, e[0]};
        if (equal(op, "Unary") && a[1] == 1)
            return {equal(value, "Deref") ? Deref : Negate, e[0]};
        if (equal(op, "Ret") || equal(op, "Break") || equal(op, "Continue"))
            return {Constant, Never};
        if (equal(op, "Assign") || equal(op, "AssignOp"))
            return {Constant, Tuple};
        if (equal(op, "Let"))
            return {Constant, Bool};
        if (equal(op, "Binary") && a[1] == 2) {
            if (equal(value, "Eq") || equal(value, "Ne") || equal(value, "Lt") ||
                equal(value, "Gt") || equal(value, "Ge") || equal(value, "Le") ||
                equal(value, "And") || equal(value, "Or"))
                return {Constant, Bool};
            return {Arithmetic, e[0], e[1]};
        }
        if (equal(op, "If") && a[1] == 2)
            return {Constant, Tuple};
        if (equal(op, "If") && a[1] == 3)
            return {Join, e[1], e[2]};
        if (equal(op, "Block") && a[1] == 1) {
            auto b = args(e[0]);
            if (b[1] > b[3])
                return {Tail, children(e[0])[b[3]]};
        }
        return unknown;
    }
};
HD U solve(Rule r, const U *t) {
    if (r.op == Constant)
        return r.x;
    U x = t[r.x], refs = x >> 24, base = x & 0xffffff;
    switch (r.op) {
    case Copy:
        return x;
    // A divergent tail can coerce to the enclosing expected type.
    // Leave that obligation pending until contextual inference exists.
    case Tail:
        return x == Never ? 0 : x;
    case Shared:
    case Mutable:
        if (x && refs < 64)
            return base | ((refs * 4 + r.op - 1) << 24);
        break;
    case Deref:
        if (refs)
            return base | ((refs >> 2) << 24);
        break;
    case Join:
        if (x == t[r.y])
            return x;
        break;
    case Negate:
        if (x == Bool || (x >= Usize && x <= F64))
            return x;
        break;
    case Arithmetic:
        if (x >= Usize && x <= F64 && x == t[r.y])
            return x;
        break;
    }
    return 0;
}
// Parallel Jacobi sweeps. A zero is unresolved. A terminal mismatch is
// reported separately and never used to publish an executable.
template <int stage> HD void step(Memory m, Layout l, U i, U round) {
    Crate q{m.raw + l.start, l, m.defs + l.base, m.binding + l.base};
    U j = l.base + i;
    auto in = (round % 2 ? m.b : m.a) + l.base;
    auto out = (round % 2 ? m.a : m.b) + l.base;
    if constexpr (stage == 0)
        q.index(i);
    if constexpr (stage == 1)
        m.rule[j] = q.lower(i);
    if constexpr (stage == 2)
        out[i] = solve(m.rule[j], in);
    if constexpr (stage == 3) {
        U result = in[i];
        if (solve(m.rule[j], in) != result)
            result = None;
        if (q.kind(i, "Expr") && q.tag(i, "Assign") && q.args(i)[1] == 2) {
            auto e = q.children(i);
            U left = in[e[0]], right = in[e[1]];
            if (left && right && left <= F64 && right <= F64 && right != Never && left != right)
                result = None - 1;
        }
        m.result[j] = result;
    }
}
#ifdef __CUDACC__
template <int stage> __global__ void kernel(Memory m, Batch batch, U round) {
    auto l = batch.crates[blockIdx.y];
    U i = blockIdx.x * Width + threadIdx.x;
    if (i < l.n)
        step<stage>(m, l, i, round);
}
#endif
template <int stage> void launch(Memory m, Batch batch, U round = 0) {
#ifdef __CUDACC__
    kernel<stage><<<dim3((batch.maxN + Width - 1) / Width, batch.count), Width>>>(m, batch, round);
#else
#pragma omp parallel for schedule(static)
    for (U offset = 0; offset < batch.size; offset += Width) {
        for (U k = 0; k < batch.count; k++) {
            const auto &l = batch.crates[k];
            U hi = std::min(l.base + l.n, offset + Width);
            for (U j = std::max(l.base, offset); j < hi; j++)
                step<stage>(m, l, j - l.base, round);
        }
    }
#endif
}
#if defined(EARLY) && !defined(__CUDACC__)
// An alternative CPU schedule avoids extra sweeps
// after convergence. The normal terminal check still applies.
static U converge(Memory m, const Batch &batch) {
    for (U r = 0; r < Rounds; r++) {
        U changed = 0;
#pragma omp parallel for reduction(| : changed) schedule(static)
        for (U offset = 0; offset < batch.size; offset += Width) {
            for (U k = 0; k < batch.count; k++) {
                const auto &l = batch.crates[k];
                U hi = std::min(l.base + l.n, offset + Width);
                auto in = r % 2 ? m.b : m.a, out = r % 2 ? m.a : m.b;
                for (U j = std::max(l.base, offset); j < hi; j++) {
                    out[j] = solve(m.rule[j], in + l.base);
                    changed |= out[j] ^ in[j];
                }
            }
        }
        if (!changed)
            return r + 1;
    }
    return Rounds;
}
#endif
int main(int argc, char **argv) {
    check(argc >= 3);
    Batch batch;
    Words raw;
    for (int i = 2; i < argc; i++)
        append(batch, raw, argv[i]);
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    U n = batch.size;
    size_t input = raw.size() * 4, bytes = input + 8 * n * 4;
    Words result(n);
    U *p;
#ifdef __CUDACC__
    CUDA(cudaMalloc(&p, bytes));
#else
    int threads = 0;
#pragma omp parallel
    {
#pragma omp single
        threads = omp_get_num_threads();
    }
    check(threads == 8);
    Words storage(4 * n);
    std::vector<Rule> rules(n);
    p = storage.data();
#endif
#ifdef __CUDACC__
    U *v = p + raw.size();
#else
    U *v = p;
#endif
#ifdef __CUDACC__
    Memory m{p, v, v + n, v + 2 * n, v + 3 * n, v + 4 * n, reinterpret_cast<Rule *>(v + 5 * n)};
#else
    Memory m{raw.data(), v, v + n, v + 2 * n, v + 3 * n, result.data(), rules.data()};
#endif
    auto us = [&]() {
        return std::chrono::duration<double, std::micro>(Clock::now() - start).count();
    };
    printf("%.3f\n", us());
    for (int r = 0; r < 17; r++) {
        start = Clock::now();
#ifdef __CUDACC__
        CUDA(cudaMemcpy(p, raw.data(), input, cudaMemcpyHostToDevice));
        CUDA(cudaMemset(v, 0, 3 * n * 4));
#else
        std::fill(v, v + 3 * n, 0);
#endif
        launch<0>(m, batch);
        launch<1>(m, batch);
#ifdef EARLY
        U rounds = converge(m, batch);
#else
        U rounds = Rounds;
        for (U j = 0; j < rounds; j++)
            launch<2>(m, batch, j);
#endif
        launch<3>(m, batch, rounds);
#ifdef __CUDACC__
        CUDA(cudaGetLastError());
        CUDA(cudaMemcpy(result.data(), m.result, n * 4, cudaMemcpyDeviceToHost));
#endif
        printf("%.3f\n", us());
    }
    std::ofstream out(argv[1], std::ios::binary);
    out.write(reinterpret_cast<char *>(result.data()), n * 4);
    out.close();
    check(bool(out));
#ifdef __CUDACC__
    CUDA(cudaFree(p));
#endif
}
