#include <cstdlib>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#include "resolve.cuh"

namespace syntax {
constexpr U WordBlock = 128;
#ifdef __CUDACC__
void check(cudaError_t code) {
    if (code != cudaSuccess)
        throw std::runtime_error(cudaGetErrorString(code));
}
__global__ void lines(const Source *src, Arena *a, U n) {
    U i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i < n)
        lex(*src, *a, i);
}
// Scan token counts and nesting depth together. A second scan on the
// declaration mask assigns stable body IDs independent of arrival order.
DEVICE Rank prefix(Rank v) {
    __shared__ Rank totals[Tile / 32];
    U lane = threadIdx.x % 32, warp = threadIdx.x / 32;
    for (U d = 1; d < 32; d *= 2) {
        Rank p{__shfl_up_sync(~0u, v.count, d), __shfl_up_sync(~0u, v.level, d)};
        if (lane >= d)
            v = add(v, p);
    }
    if (lane == 31)
        totals[warp] = v;
    __syncthreads();
    Rank before{};
    for (U j = 0; j < warp; ++j)
        before = add(before, totals[j]);
    return add(v, before);
}
template <bool Bodies> __global__ void tileRanks(Arena *a, U n) {
    U i = blockIdx.x * Tile + threadIdx.x;
    Rank v{};
    if (i < n)
        v = Bodies ? Rank{int(a->hasOwner(i + 1)), 0} : weight(a->raw[i]);
    Rank end = prefix(v);
    if (i < n)
        a->rank[i] = {end.count - v.count, end.level - v.level};
    if (threadIdx.x == Tile - 1)
        a->totals[blockIdx.x] = end;
}
template <bool Bodies> __global__ void starts(Arena *a, U count) {
    U j = threadIdx.x;
    Rank v = j < count ? a->totals[j] : Rank{};
    Rank end = prefix(v);
    if (j < count)
        a->totals[j] = {end.count - v.count, end.level - v.level};
    if (j == Tile - 1) {
        if (Bodies) {
            if (end.count > int(MaxBodies))
                reject(a->out, 0, Overflow);
            else
                a->out.bodies = end.count;
        } else
            a->out.tokens = end.count;
    }
}
template <bool Bodies> __global__ void materialize(Arena *a, U n) {
    U i = blockIdx.x * Tile + threadIdx.x;
    if (i >= n)
        return;
    Rank before = add(a->rank[i], a->totals[blockIdx.x]);
    if (Bodies) {
        if (a->hasOwner(i + 1) && before.count < int(MaxBodies))
            a->out.body[before.count + 1] = a->pending[i + 1];
    } else
        scatter(*a, i, before);
}
template <bool Bodies> void compact(Arena *a, U n) {
    U tiles = (n + Tile - 1) / Tile;
    tileRanks<Bodies><<<tiles, Tile>>>(a, n);
    starts<Bodies><<<1, Tile>>>(a, tiles);
    materialize<Bodies><<<tiles, Tile>>>(a, n);
}
__global__ void checkpoint(Arena *a) { a->stop = (a->out.error != ~Wide(0)); }
enum Pass { Pair, Configure, Owners, Paths, Bindings, Uses, Loans, Bodies };
template <Pass P> __global__ void visit(const Source *s, Arena *a) {
    U i = blockDim.x * blockIdx.x + threadIdx.x + 1;
    if (a->stop || i > a->out.tokens)
        return;
    Resolve q{{{*s, *a}}};
    if (P == Pair)
        q.link(i);
    if (P == Configure)
        q.configure(i);
    if (P == Owners)
        q.discover(i);
    if (P == Paths)
        q.identify(i);
    if (P == Bindings)
        a->nodes[i] = q.classify(i);
    if (P == Uses)
        a->resolved[i] = q.lookup(i);
    if (P == Loans)
        q.check_loan(i);
    if (P == Bodies && i <= a->out.bodies)
        q.facts(i, 0, 1).store(a->out.body[i]);
}
__global__ void depths(Arena *a) {
    U i = blockDim.x * blockIdx.x + threadIdx.x + 1;
    U d = i <= a->out.tokens ? a->tokens[i].depth : 0;
    for (U delta = 16; delta; delta /= 2)
        d = min(d, __shfl_down_sync(~0u, d, delta));
    if (threadIdx.x % 32 == 0)
        a->floor[(i - 1) / 32] = d;
}
__global__ void pairTiles(const Source *s, Arena *a) {
    View{*s, *a}.link(blockIdx.x * blockDim.x + threadIdx.x + 1, true);
}
#ifdef WARP_DELIMITERS
#include "../lexer-warp-delimiters/pair.cuh"
#endif
DEVICE U warpSum(U x) {
    for (U d = 16; d; d /= 2)
        x += __shfl_down_sync(~0u, x, d);
    return x;
}
__global__ void implIds(const Source *s, Arena *a) {
    U id = blockIdx.x + 1;
    if (a->stop || id > a->out.bodies)
        return;
    Resolve q{{{*s, *a}}};
    Body &b = a->out.body[id];
    if (!threadIdx.x)
        q.identify(id, true);
    if (b.kind != Method && b.kind != Generated)
        return;
    U partial = 0;
    for (U j = threadIdx.x + 1; j <= q.n(); j += Tile)
        partial += q.contribution(b, j);
    partial = warpSum(partial);
    __shared__ U counts[Tile / 32];
    if (threadIdx.x % 32 == 0)
        counts[threadIdx.x / 32] = partial;
    __syncthreads();
    if (threadIdx.x < 32) {
        U total = warpSum(threadIdx.x < Tile / 32 ? counts[threadIdx.x] : 0);
        if (!threadIdx.x) {
            if (!total)
                return q.error(b.first, UnsupportedItem);
            b.ordinal = total - 1;
        }
    }
}
__global__ void ownerFacts(const Source *s, Arena *a) {
    U id = blockIdx.x + 1;
    if (a->stop || id > a->out.bodies)
        return;
    Resolve q{{{*s, *a}}};
    auto v = q.facts(id, threadIdx.x, 32);
    Resolve::Facts total{warpSum(v.bindings),    warpSum(v.captures), warpSum(v.branches),
                         warpSum(v.lifetimes),   warpSum(v.patterns), warpSum(v.loans),
                         warpSum(v.macro_calls), warpSum(v.edges),    warpSum(v.fingerprint)};
    if (!threadIdx.x)
        total.store(a->out.body[id]);
}
struct Driver {
    static constexpr size_t scratch() {return sizeof(Arena);}
    Source *src;
    Arena *a;
    bool indexed = std::getenv("LEXER_PARALLEL") != nullptr;
    Driver() {
        check(cudaMalloc(&src, sizeof(Source)));
        check(cudaMalloc(&a, sizeof(Arena)));
    }
    ~Driver() {
        cudaFree(a);
        cudaFree(src);
    }
    template <class Finish> void process(const Source &s,Finish finish) {
        U n = s.start[Files];
        check(cudaMemcpyAsync(src, &s, sizeof(s.start) + n, cudaMemcpyHostToDevice));
        processDevice(src, n, finish);
    }
    template <class Finish> void processDevice(Source *src, U n, Finish finish) {
        U blocks = (n + WordBlock - 1) / WordBlock;
        check(cudaMemsetAsync(a, 0, sizeof(Arena)));
        check(cudaMemsetAsync(&a->out.error, 0xff, sizeof(Wide)));
        lines<<<blocks, WordBlock>>>(src, a, n);
        compact<false>(a, n);
        if (indexed) {
            depths<<<blocks, WordBlock>>>(a);
#ifdef WARP_DELIMITERS
            pairWarps<<<blocks * 32, WordBlock>>>(src, a);
#else
            pairTiles<<<blocks, WordBlock>>>(src, a);
#endif
        } else
            visit<Pair><<<blocks, WordBlock>>>(src, a);
        checkpoint<<<1, 1>>>(a);
        visit<Configure><<<blocks, WordBlock>>>(src, a);
        visit<Owners><<<blocks, WordBlock>>>(src, a);
        compact<true>(a, n);
        checkpoint<<<1, 1>>>(a);
        if (indexed)
            implIds<<<MaxBodies, Tile>>>(src, a);
        else
            visit<Paths><<<MaxBodies / 32, 32>>>(src, a);
        visit<Bindings><<<blocks, WordBlock>>>(src, a);
        visit<Uses><<<blocks, WordBlock>>>(src, a);
        visit<Loans><<<blocks, WordBlock>>>(src, a);
        if (indexed)
            ownerFacts<<<MaxBodies, 32>>>(src, a);
        else
            visit<Bodies><<<MaxBodies / 32, 32>>>(src, a);
        check(cudaGetLastError());
        finish(src,a);
    }
    void run(const Source &s, Result &out) {
        process(s,[&](Source *,Arena *data) {
            check(cudaMemcpy(&out,&data->out,sizeof(out),cudaMemcpyDeviceToHost));
        });
    }
};
#else
struct Driver {
    static constexpr size_t scratch() {return sizeof(Arena);}
    std::unique_ptr<Arena> data{new Arena};
    bool indexed = std::getenv("LEXER_PARALLEL") != nullptr;
    // Count each declaration once, reusing lookup scratch until Uses.
    static void identify(Resolve &q, Arena &a) {
        U explicitSeen[Files]{}, derived[Files]{};
        for (U i = 1; i <= q.n(); ++i) {
            if (a.hidden[i])
                continue;
            U f = q.file(i);
            explicitSeen[f] += q.implementation(i);
            bool generated = q.derive(i);
            if (generated)
                derived[f] += q.impls(i);
            a.resolved[i] = generated ? derived[f] : explicitSeen[f];
        }
        for (U i = 1; i <= a.out.bodies; ++i) {
            q.identify(i, true);
            auto &b = a.out.body[i];
            if (b.kind != Generated && b.kind != Method)
                continue;
            U count =
                b.kind == Generated ? explicitSeen[b.file] + a.resolved[b.symbol] : a.resolved[b.receiver];
            if (!count)
                q.error(b.first, UnsupportedItem);
            else
                b.ordinal = count - 1;
        }
    }
    template <class Finish> void process(const Source &s,Finish finish) {
        U n = s.start[Files];
        Arena &a = *data;
        if (indexed) {
            a.out = {};
            std::memset(a.raw, 0, sizeof(Token) * n);
            a.tokens[0] = {};
            a.links[0] = {};
        } else
            std::memset(&a, 0, sizeof(a));
        a.out.error = ~Wide(0);
        Resolve q{{{s, a}}};
        for (U i = 0; i < n; ++i)
            lex(s, a, i);
        Rank before{};
        for (U i = 0; i < n; ++i) {
            scatter(a, i, before);
            before = add(before, weight(a.raw[i]));
        }
        a.out.tokens = before.count;
        if (indexed) {
#ifdef GRAPH_OWNER_POOL
            a.pending.count = 0;
            std::memset(a.pending.slot, 0, sizeof(U) * (q.n() + 1));
#else
            std::memset(a.pending, 0, sizeof(Body) * (q.n() + 1));
#endif
            std::memset(a.hidden, 0, sizeof(U) * (q.n() + 1));
            std::memset(a.resolved, 0, sizeof(U) * (q.n() + 3));
            U parent = 0;
            for (U i = 1; i <= q.n(); ++i) {
                U k = q.kind(i);
                if (a.tokens[i].depth > 256)
                    q.error(i, Delimiter);
                if (close(k)) {
                    if (!parent || q.file(parent) != q.file(i) || q.kind(parent) + (k == ')' ? 1 : 2) != k)
                        q.error(i, Delimiter);
                    else {
                        a.links[parent].mate = i;
                        a.links[i] = {q.parent(parent), parent};
                        parent = q.parent(parent);
                    }
                } else {
                    a.links[i] = {parent, 0};
                    if (open(k))
                        parent = i;
                }
            }
            while (parent) {
                q.error(parent, Delimiter);
                parent = q.parent(parent);
            }
        } else
            for (U i = 1; i <= q.n(); ++i)
                q.link(i);
        if (a.out.error == ~Wide(0)) {
            for (U i = 1; i <= q.n(); ++i)
                q.configure(i);
            for (U i = 1; i <= q.n(); ++i)
                q.discover(i);
            for (U i = 1; i <= q.n(); ++i)
                if (a.hasOwner(i)) {
                    if (a.out.bodies == MaxBodies) {
                        reject(a.out, 0, Overflow);
                        a.out.bodies = 0;
                        break;
                    }
                    a.out.body[++a.out.bodies] = a.pending[i];
                }
        }
        if (a.out.error == ~Wide(0)) {
            if (indexed)
                identify(q, a);
            else
                for (U i = 1; i <= a.out.bodies; ++i)
                    q.identify(i);
            U next = 1, current = 0;
            for (U i = 1; i <= q.n(); ++i) {
                if (indexed) {
                    while (current && a.out.body[current].last < i)
                        current = a.out.body[current].parent;
                    if (next <= a.out.bodies && i == a.out.body[next].first)
                        current = next++;
                }
                a.nodes[i] = indexed ? q.classify(i, current) : q.classify(i);
            }
            for (U i = 1; i <= q.n(); ++i)
                a.resolved[i] = q.lookup(i);
            for (U i = 1; i <= q.n(); ++i)
                q.check_loan(i);
            for (U i = 1; i <= a.out.bodies; ++i)
                q.facts(i, 0, 1).store(a.out.body[i]);
        }
        finish(&s,&a);
    }
    void run(const Source &s, Result &out) {
        process(s,[&](const Source *,Arena *data) { out=data->out; });
    }
};
#endif
using Clock = std::chrono::steady_clock;
long long tick() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count();
}
} // namespace syntax

template <class Pipeline, class Output> int runSource(int argc, char **argv) try {
    using namespace syntax;
    auto start = tick();
    if (argc != 4)
        throw std::runtime_error("worker src-directory output repeats");
    int count = std::stoi(argv[3]);
    if (count < 1 || count > 1000)
        throw std::runtime_error("bad repeats");
    Pipeline driver;
    auto ready = tick();
    auto storage = std::make_unique<Output[]>(2);
    auto &out=storage[0], &first=storage[1];
    for (int round = 0; round < count; ++round) {
        auto begin = tick();
        Source src;
        U file = 0, n = 0;
        for (auto name : {"lib.rs", "cursor.rs", "unescape.rs"}) {
            src.start[file++] = n;
            std::ifstream input(std::string(argv[1]) + "/" + name, std::ios::binary);
            if (!input)
                throw std::runtime_error(name);
            input.read(src.bytes + n, MaxBytes - n);
            if (!input.eof() || input.gcount() == 0)
                throw std::runtime_error("empty or oversized source");
            n += input.gcount();
        }
        src.start[Files] = n;
        auto loaded = tick();
        driver.run(src, out);
        auto end = tick();
        if (!round)
            first = out;
        else if (std::memcmp(&out, &first, sizeof(out)))
            throw std::runtime_error("inconsistent response");
        if (round + 1 == count) {
            std::ofstream result(argv[2], std::ios::binary);
            result.write(reinterpret_cast<const char *>(&out), sizeof(out));
            result.close();
            if (!result)
                throw std::runtime_error("output");
        }
        std::cout << round << " " << ready - start << " " << loaded - begin << " " << end - loaded << " "
                  << sizeof(src.start) + n << " " << sizeof(out) << " " << driver.scratch() << "\n";
    }
    return 0;
} catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
}

#ifndef LEXER_FRONT
int main(int argc,char **argv) { return runSource<syntax::Driver,syntax::Result>(argc,argv); }
#endif
