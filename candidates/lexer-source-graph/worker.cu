#define LEXER_FRONT
#include "../lexer-source/worker.cu"
#include "view_code.cuh"
namespace graph {
DEVICE bool aggregate(Resolve q, U b) {
    auto &body = q.a.out.body[b];
    return body.kind == Generated && !copyClone(q, body);
}

DEVICE void build(Resolve q, Module &g, U b, Response &r) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    if (!aggregate(q, b)) {
        buildTree(q, g, b);
        construct(q, g, b, r.signatures[b]);
        lowerViews(q, g, b, r);
        return;
    }
    auto body = q.a.out.body[b];
    Expansion{q, g, g.jobs[b], body.symbol, trait(q, body.symbol), {}, 0}.run(body.receiver);
}

DEVICE void lowerGraph(Resolve q, Module &g, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    if (!aggregate(q, b) && !g.jobs[b].nir)
        return compile(q, g, b);
    auto &j = g.jobs[b];
    if (!j.reason)
        ViewCode{j, nullptr, 0, 0}.run();
}

// Do not publish a partial library on a failed derive obligation or a direct
// return of a reference to stack storage. Aliases through calls still need
// region inference before they can be admitted to the executable path.
DEVICE void validate(Resolve q, Module &g, U b) {
    if (b > q.a.out.bodies)
        return;
    auto &body = q.a.out.body[b];
    if (body.kind == Generated) {
        auto &j = g.jobs[b];
        if (j.reason)
            reject(q.a.out, j.at, j.reason == Dependency ? UnavailableDerive : UnsupportedItem);
        return;
    }
    if (body.kind != Function && body.kind != Method)
        return;
    if (g.jobs[b].reason == TypeMismatch)
        reject(q.a.out, g.jobs[b].at, WrongFieldType);
    U arrow = q.mate(body.params) + 1;
    if (q.kind(arrow) != Arrow || q.kind(arrow + 1) != '&')
        return;
    for (U i = body.value + 1; i < body.last; ++i) {
        if (q.kind(i) != '&')
            continue;
        U arg = i + 1 + q.word(i + 1, "mut");
        U def = q.a.resolved[arg];
        if (def && q.a.nodes[def].role == Local &&
            (arg + 1 == body.last || (q.word(i - 1, "return") && q.kind(arg + 1) == ';')))
            reject(q.a.out, q.at(i), EscapingLocal);
    }
}

#ifdef __CUDACC__
__global__ void names(const Source *s, Arena *a, Module *g) {
    if (a->out.error == ~Wide(0)) {
        Resolve q{{{*s, *a}}};
        U i = blockIdx.x * blockDim.x + threadIdx.x + 1;
        indexName(q, i, g->scope);
        indexType(q, i, g->names);
    }
}
__global__ void definitions(const Source *s, Arena *a, Module *g) {
    declare(Resolve{{{*s, *a}}}, *g, blockIdx.x);
}
__global__ void signatures(const Source *s, Arena *a, Module *g, Response *r) {
    resolveSignature(Resolve{{{*s, *a}}}, g->names, blockIdx.x + 1, *r);
}
__global__ void expand(const Source *s, Arena *a, Module *g, Response *r) {
    build(Resolve{{{*s, *a}}}, *g, blockIdx.x + 1, *r);
}
__global__ void obligations(const Source *s, Arena *a, Module *g) {
    // The entire owner set fits in one CTA. Read the initial status before
    // any lane records its diagnostic with atomicMin.
    bool ready = a->out.error == ~Wide(0);
    __syncthreads();
    if (ready)
        validate(Resolve{{{*s, *a}}}, *g, threadIdx.x + 1);
}
__global__ void lower(const Source *s, Arena *a, Module *g) {
    lowerGraph(Resolve{{{*s, *a}}}, *g, blockIdx.x + 1);
}
__global__ void offsets(const Arena *a, Module *g, Reply *r) { layout(*a, *g, *r); }
__global__ void artifact(const Source *s, Arena *a, Module *g, Reply *r) {
    publish<ViewCode>(Resolve{{{*s, *a}}}, *g, *r, blockIdx.x + 1, threadIdx.x, blockDim.x);
}
#endif
struct Pipeline : Driver {
    static constexpr size_t scratch() { return Driver::scratch() + sizeof(Module) + sizeof(Response); }
#ifdef __CUDACC__
    Module *g;
    Response *r;
    Pipeline() {
        indexed = true;
        check(cudaMalloc(&g, sizeof(Module)));
        check(cudaMalloc(&r, sizeof(Response)));
    }
    ~Pipeline() {
        cudaFree(r);
        cudaFree(g);
    }
    void run(const Source &s, Response &result) {
        process(s, [&](Source *src, Arena *a) {
            check(cudaMemsetAsync(r, 0, sizeof(Response)));
            check(cudaMemsetAsync(&g->names.count, 0, sizeof(U)));
            check(cudaMemsetAsync(&g->scope, 0, sizeof(Scope)));
            names<<<(s.start[Files] + Tile - 1) / Tile, Tile>>>(src, a, g);
            definitions<<<MaxBodies, 1>>>(src, a, g);
            signatures<<<MaxBodies, 1>>>(src, a, g, r);
            expand<<<MaxBodies, 1>>>(src, a, g, r);
            obligations<<<1, MaxBodies>>>(src, a, g);
            lower<<<MaxBodies, 1>>>(src, a, g);
            offsets<<<1, Tile>>>(a, g, &r->object);
            artifact<<<MaxBodies, 32>>>(src, a, g, &r->object);
            check(cudaGetLastError());
            check(cudaMemcpy(&result, r, sizeof(Response), cudaMemcpyDeviceToHost));
        });
    }
#else
    std::unique_ptr<Module> g{new Module};
    Pipeline() { indexed = true; }
    void run(const Source &s, Response &result) {
        process(s, [&](const Source *src, Arena *a) {
            std::memset(&result, 0, sizeof(Response));
            Resolve q{{{*src, *a}}};
            g->scope = {};
            g->names.count = 0;
            if (a->out.error == ~Wide(0)) {
                for (U k = 1; k <= q.n(); k++) {
                    indexName(q, k, g->scope);
                    indexType(q, k, g->names);
                }
                for (U k = 0; k < MaxBodies; k++)
                    declare(q, *g, k);
                for (U b = 1; b <= a->out.bodies; b++)
                    resolveSignature(q, g->names, b, result);
                for (U b = 1; b <= a->out.bodies; b++)
                    build(q, *g, b, result);
                for (U b = 1; b <= a->out.bodies; b++)
                    validate(q, *g, b);
                for (U b = 1; b <= a->out.bodies; b++)
                    lowerGraph(q, *g, b);
            }
            layout(*a, *g, result.object);
            for (U b = 1; b <= a->out.bodies; b++)
                publish<ViewCode>(q, *g, result.object, b, 0, 1);
        });
    }
#endif
};
} // namespace graph
#ifndef GRAPH_LIBRARY
int main(int argc, char **argv) { return runSource<graph::Pipeline, graph::Response>(argc, argv); }
#endif
