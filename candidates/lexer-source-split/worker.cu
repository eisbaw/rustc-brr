#define GRAPH_LIBRARY
#include "../lexer-source-graph/worker.cu"

#ifdef LEXER_CONTROL_FLOW
#include "../lexer-flow/flow.cuh"
#endif

namespace split {
#ifdef LEXER_CONTROL_FLOW
using Backend = flow::FlowCode;
#else
using Backend = graph::ViewCode;
#endif
using namespace graph;
// All offsets are token or expression indices. Fragment IDs are private,
// so allocation order cannot affect either the expression tree or the ELF.
constexpr U CapacityBlocks = 384;
struct Partition {
    U count;
    U slot[MaxTokens], token[CapacityBlocks + 1], limit[CapacityBlocks + 1];
    Tree parts[CapacityBlocks + 1], parents[MaxBodies + 1];
#ifdef SHARED_BODIES
    flow::BodyCycles bodies[MaxBodies + 1];
    Wide parsing[MaxBodies + CapacityBlocks + 1];
#endif
};

#ifdef __CUDACC__
__host__
#endif
DEVICE bool large(const Body &b) { return b.kind != Generated && b.last > b.value + 88; }

// Only propose comma-delimited arms. The parent parser must reach this
// exact token in ArmStart state before consuming one. The independent
// parser must also consume the complete proposed interval.
DEVICE U armEnd(Resolve q, U start) {
    if ((q.kind(start - 1) != ',' && q.kind(start - 1) != '{') || q.kind(q.parent(start)) != '{' ||
        close(q.kind(start)))
        return 0;
    U end = q.mate(q.parent(start)), arrows = 0;
    for (U k = start; k <= end && k <= start + 144; ++k) {
        U op = q.kind(k);
        if (k == end || op == ',')
            return arrows == 1 ? k : 0;
        if (op == MatchArrow && ++arrows > 1)
            return 0;
        if (open(op))
            k = q.mate(k);
    }
    return 0;
}

DEVICE void discover(Resolve q, Partition &p, U token) {
    if (token > q.n())
        return;
    p.slot[token] = 0;
    if (q.a.hidden[token])
        return;
    bool block = q.kind(token) == '{';
#ifndef ARM_SCHEDULE
    if (!block)
        return;
#endif
    U b = q.a.nodes[token].body;
    if (!b || !large(q.a.out.body[b]) || token <= q.a.out.body[b].value)
        return;
    U end = block ? q.mate(token) + 1 : armEnd(q, token);
    if (!end || (block && (end < token + 11 || end > token + 145)))
        return;
#ifdef __CUDACC__
    U slot = atomicAdd(&p.count, 1u) + 1;
#else
    U slot = ++p.count;
#endif
    if (slot <= CapacityBlocks) {
        p.slot[token] = slot;
        p.token[slot] = token;
        p.limit[slot] = end;
    }
}

DEVICE void fragment(Resolve q, Partition &p, U slot) {
    if (slot > p.count || p.count > CapacityBlocks)
        return;
    U token = p.token[slot];
    Tree &t = p.parts[slot];
    t.root = t.count = t.error = 0;
    bool arm = q.kind(token) != '{';
    Reader r{q, t, token, p.limit[slot] + arm, 0, 0, {}};
    if (!arm)
        return r.run();
    r.push(Reader::ArmStart);
    U budget = 16 * Limit;
    while (r.top && !t.error && budget--)
        r.step(r.stack[r.top - 1]);
    if (r.top || !r.returned || r.pos != p.limit[slot])
        r.fail();
    if (!t.error)
        t.root = r.returned;
}

// Only the owning Pratt parser decides whether a brace starts a block.
// Record, match, disabled and pattern braces never substitute themselves.
DEVICE void skeleton(Resolve q, Partition &p, U b) {
    const auto &body = q.a.out.body[b];
    auto &t = p.parents[b];
    t.root = t.count = t.error = 0;
    Reader r{q, t, body.value, body.last + (body.kind != Constant), 0, 0, {}};
    r.push();
    U budget = 16 * Limit;
    while (r.top && !t.error && budget--) {
        auto &f = r.stack[r.top - 1];
        bool arm = f.step == Reader::ArmStart && r.kind() != '{';
        if ((arm || (f.step == Reader::Start && r.kind() == '{')) && r.pos < r.stop && p.slot[r.pos] &&
            p.limit[p.slot[r.pos]] <= r.stop) {
            U token = r.pos;
            r.pos = p.limit[p.slot[token]];
            r.begin(f, arm ? ArmExpr : BlockExpr, token);
            if (t.error)
                break;
            t.nodes[f.node].child = Limit + p.slot[token];
            if (arm)
                r.complete(f);
            else
                r.finish(f);
        } else
            r.step(f);
    }
    if (r.top || !r.returned || r.pos != r.stop)
        r.fail();
    if (!t.error)
        t.root = r.returned;
}

DEVICE void task(Resolve q, Module &g, Response &r, Partition &p, U id) {
    if (q.a.out.error != ~Wide(0) || p.count > CapacityBlocks)
        return;
    if (id > MaxBodies)
        return fragment(q, p, id - MaxBodies);
    if (id > q.a.out.bodies)
        return;
    if (large(q.a.out.body[id]))
        skeleton(q, p, id);
    else
        build(q, g, id, r);
}

DEVICE U extra(Partition &p, const Expr &x) {
    if (x.child <= Limit)
        return 0;
    auto &t = p.parts[x.child - Limit];
    if (t.error || t.root != 1 || !t.count || t.nodes[1].op != x.op || t.nodes[1].token != x.token)
        return Limit + 1;
    return t.count - 1;
}

// A prefix sum inserts every block's descendants immediately after its
// root, preserving serial allocation order, child edges and sibling links.
DEVICE void assemble(Resolve q, Module &g, Response &r, Partition &p, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies || !large(q.a.out.body[b]))
        return;
    Job &j = g.jobs[b];
    Tree &t = j.t;
    const auto &parent = p.parents[b];
    if (parent.error || !parent.root) {
#ifdef __CUDACC__
        if (threadIdx.x)
            return;
#endif
        t.root = t.count = j.nir = j.words = j.imports = 0;
        j.sig = {};
        j.reason = Syntax;
        j.at = q.at(parent.error);
        return;
    }
#ifdef __CUDACC__
    U lane = threadIdx.x, stride = blockDim.x;
    __shared__ U index[Limit + 2];
    U shift = 0;
    for (U begin = 1; begin <= parent.count; begin += Tile) {
        U i = begin + lane;
        U delta = i <= parent.count ? extra(p, parent.nodes[i]) : 0;
        U sum = prefix({int(delta), 0}).count;
        if (i <= parent.count)
            index[i] = i + shift + sum - delta;
        if (lane == Tile - 1 || i == parent.count) {
            if (i <= parent.count)
                index[i + 1] = i + 1 + shift + sum;
        }
        __syncthreads();
        if (begin + Tile <= parent.count)
            shift = index[begin + Tile] - (begin + Tile);
        __syncthreads();
    }
#else
    U lane = 0, stride = 1;
    U index[Limit + 2];
    index[1] = 1;
    for (U i = 1; i <= parent.count; i++)
        index[i + 1] = index[i] + 1 + extra(p, parent.nodes[i]);
#endif
    U n = index[parent.count + 1] - 1;
    if (n > Limit) {
        if (!lane) {
            t.root = t.count = j.nir = j.words = j.imports = 0;
            j.sig = {};
            j.reason = Capacity;
            j.at = q.a.out.body[b].symbol_at;
        }
        return;
    }
    for (U i = lane + 1; i <= parent.count; i += stride) {
        auto x = parent.nodes[i];
        if (x.next)
            x.next = index[x.next];
        if (x.child > Limit) {
            auto &block = p.parts[x.child - Limit];
            x.child = block.nodes[1].child;
            if (x.child)
                x.child += index[i] - 1;
            for (U k = 2; k <= block.count; k++) {
                auto child = block.nodes[k];
                if (child.child)
                    child.child += index[i] - 1;
                if (child.next)
                    child.next += index[i] - 1;
                t.nodes[index[i] + k - 1] = child;
            }
        } else if (x.child)
            x.child = index[x.child];
        t.nodes[index[i]] = x;
    }
    for (U i = lane; i <= n; i += stride)
        j.facts[i] = {};
#ifdef __CUDACC__
    __syncthreads();
    if (lane)
        return;
#endif
    t.count = n;
    t.root = index[parent.root];
    t.nodes[0] = {};
    t.error = 0;
    j.reason = j.at = j.nir = j.words = j.imports = 0;
    j.sig = {};
    signature(q, g.scope, b, j);
    construct(q, g, b, r.signatures[b]);
    lowerViews(q, g, b, r);
}

#ifdef __CUDACC__
__global__ void indexBlocks(const Source *src, Arena *a, Partition *p) {
    if (a->out.error == ~Wide(0))
        discover(Resolve{{{*src, *a}}}, *p, blockIdx.x * blockDim.x + threadIdx.x + 1);
}
#ifdef SHARED_BODIES
__global__ void parseBlocks(const Source *src, Arena *a, Module *g, Response *r, Partition *p,
                            bool timed) {
    Wide start = timed ? clock64() : 0;
    task(Resolve{{{*src, *a}}}, *g, *r, *p, blockIdx.x + 1);
    if (timed)
        p->parsing[blockIdx.x + 1] = clock64() - start;
}
#else
__global__ void parseBlocks(const Source *src, Arena *a, Module *g, Response *r, Partition *p) {
    task(Resolve{{{*src, *a}}}, *g, *r, *p, blockIdx.x + 1);
}
#endif
__global__ void joinBlocks(const Source *src, Arena *a, Module *g, Response *r, Partition *p) {
    if (p->count > CapacityBlocks) {
        if (!threadIdx.x && !blockIdx.x)
            reject(a->out, 0, Overflow);
        return;
    }
    assemble(Resolve{{{*src, *a}}}, *g, *r, *p, blockIdx.x + 1);
}
#endif
struct Split : graph::Pipeline {
    static constexpr size_t scratch() { return graph::Pipeline::scratch() + sizeof(Partition); }
#ifdef __CUDACC__
    Partition *p;
    const bool diagnostic = std::getenv("LEXER_FRAGMENT_AUDIT") != nullptr;
    void audit(const Response &result) {
        // Only in a separate diagnostic process after the terminal read.
        std::unique_ptr<Partition> saved(new Partition);
        check(cudaMemcpy(saved.get(), p, sizeof(Partition), cudaMemcpyDeviceToHost));
        const auto &inventory = result.object.inventory;
        std::cout << "reserved " << saved->count << "\n";
#ifdef SHARED_BODIES
        for (U b = 1; b <= inventory.bodies; b++) {
            std::cout << "parse " << b << " " << saved->parsing[b] << "\n";
            if (result.object.summary[b].reason)
                continue;
            auto c = saved->bodies[b];
#ifdef MATCH_ARMS
            std::cout << "arms " << b << " " << c.arms << " " << c.warps << "\n";
            for (U i = 0; i < c.warps; i++)
                std::cout << "worker " << b << " " << i << " " << c.start[i] << " " << c.finish[i] << "\n";
#endif
            std::cout << "cycles " << b << " " << c.load << " " << c.walk << " " << c.publish
                      << " " << c.layout << "\n";
        }
        for (U k = 1; k <= saved->count; k++)
            std::cout << "part " << k << " " << saved->parsing[MaxBodies + k] << "\n";
#endif
        for (U b = 1; b <= inventory.bodies; b++) {
            if (!large(inventory.body[b]))
                continue;
            const auto &t = saved->parents[b];
            std::cout << "parent " << b << " " << t.count << "\n";
            for (U i = 1; i <= t.count; i++) {
                U link = t.nodes[i].child;
                if (link <= Limit)
                    continue;
                U id = link - Limit;
                const auto &child = saved->parts[id];
                std::cout << "fragment " << b << " " << i << " " << id << " " << child.nodes[1].op << " "
                          << child.count << " " << saved->token[id] << " " << saved->limit[id] << "\n";
            }
        }
    }
    Split() { check(cudaMalloc(&p, sizeof(Partition))); }
    ~Split() { cudaFree(p); }
    void run(const Source &s, Response &result) {
        process(s, [&](Source *src, Arena *a) {
            enqueue(src, a, s.start[Files]);
            check(cudaMemcpy(&result, r, sizeof(Response), cudaMemcpyDeviceToHost));
            if (diagnostic && result.object.inventory.error == ~Wide(0) && !result.object.error)
                audit(result);
        });
    }
    void enqueue(Source *src, Arena *a, U bytes) {
        check(cudaMemsetAsync(r, 0, sizeof(Response)));
        check(cudaMemsetAsync(&g->names.count, 0, sizeof(U)));
        check(cudaMemsetAsync(&g->scope, 0, sizeof(Scope)));
        check(cudaMemsetAsync(&p->count, 0, sizeof(U)));
        U tiles = (bytes + Tile - 1) / Tile;
        names<<<tiles, Tile>>>(src, a, g);
        indexBlocks<<<tiles, Tile>>>(src, a, p);
        definitions<<<MaxBodies, 1>>>(src, a, g);
        signatures<<<MaxBodies, 1>>>(src, a, g, r);
#ifdef SHARED_BODIES
        parseBlocks<<<MaxBodies + CapacityBlocks, 1>>>(src, a, g, r, p, diagnostic);
#else
        parseBlocks<<<MaxBodies + CapacityBlocks, 1>>>(src, a, g, r, p);
#endif
        joinBlocks<<<MaxBodies, Tile>>>(src, a, g, r, p);
        obligations<<<1, MaxBodies>>>(src, a, g);
        lower<<<MaxBodies, 1>>>(src, a, g);
#ifdef LEXER_CONTROL_FLOW
#ifdef CUDA_MODULE_INDEX
        flow::indexModule<<<1, Lookup::Threads>>>(src, a, g);
#endif
        flow::resolveCalls<<<MaxBodies, 64>>>(src, a, g, r);
#ifdef PARALLEL_BINDINGS
        flow::bindingSlots<<<MaxBodies, Tile>>>(src, a, g, r);
#endif
#ifdef MATCH_ARMS
        flow::matchBodies<<<MaxBodies, 32 * flow::ArmWarps>>>(src, a, g, r, diagnostic ? p->bodies : nullptr);
#elif defined(SHARED_BODIES)
        flow::sharedBodies<<<MaxBodies, 32>>>(src, a, g, r, diagnostic ? p->bodies : nullptr);
#elif defined(WARP_DEPENDENCIES)
        flow::bodiesWithEdges<<<MaxBodies, 32>>>(src, a, g, r);
#elif defined(STREAM_WARP)
        flow::bodies<<<MaxBodies, 32>>>(src, a, g, r);
#else
        flow::bodies<<<MaxBodies, 1>>>(src, a, g, r);
#endif
#endif
        offsets<<<1, Tile>>>(a, g, &r->object);
#ifdef LEXER_CONTROL_FLOW
        flow::artifact<<<MaxBodies, 32>>>(src, a, g, &r->object);
#else
        artifact<<<MaxBodies, 32>>>(src, a, g, &r->object);
#endif
        check(cudaGetLastError());
    }
#else
    std::unique_ptr<Partition> p{new Partition};
    void run(const Source &s, Response &result) {
        process(s, [&](const Source *src, Arena *a) {
            std::memset(&result, 0, sizeof(Response));
            Resolve q{{{*src, *a}}};
            g->scope = {};
            g->names.count = p->count = 0;
            if (a->out.error == ~Wide(0)) {
                for (U k = 1; k <= q.n(); k++) {
                    indexName(q, k, g->scope);
                    indexType(q, k, g->names);
                    discover(q, *p, k);
                }
                if (p->count > CapacityBlocks)
                    reject(a->out, 0, Overflow);
                else {
                    for (U k = 0; k < MaxBodies; k++)
                        declare(q, *g, k);
                    for (U b = 1; b <= a->out.bodies; b++)
                        resolveSignature(q, g->names, b, result);
                    for (U k = 1; k <= MaxBodies + p->count; k++)
                        task(q, *g, result, *p, k);
                    for (U b = 1; b <= a->out.bodies; b++)
                        assemble(q, *g, result, *p, b);
                    for (U b = 1; b <= a->out.bodies; b++)
                        validate(q, *g, b);
                    for (U b = 1; b <= a->out.bodies; b++)
                        lowerGraph(q, *g, b);
#ifdef LEXER_CONTROL_FLOW
                    for (U b = 1; b <= a->out.bodies; b++) {
                        flow::resolve(q, *g, result, b, 0, 1);
                        flow::lower(q, *g, result, b);
                    }
#endif
                }
            }
            layout(*a, *g, result.object);
            for (U b = 1; b <= a->out.bodies; b++)
                publish<Backend>(q, *g, result.object, b, 0, 1);
        });
    }
#endif
};
} // namespace split
#ifndef GRAPH_SOURCE_LIBRARY
int main(int argc, char **argv) { return runSource<split::Split, graph::Response>(argc, argv); }
#endif
