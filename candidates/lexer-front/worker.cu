#define LEXER_FRONT
#include "../lexer-source/worker.cu"
#include "emit.cuh"
#include "closure.cuh"
namespace front {
DEVICE void buildTree(Resolve q, Workspace &w, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    auto &j = w.jobs[b];
    j.sig = {};
    j.reason = j.at = j.nir = j.words = j.imports = 0;
    parse(q, b, j.t);
    j.t.nodes[0] = {};
    for (U i = 0; i <= j.t.count; ++i)
        j.facts[i] = {};
    if (j.t.error || !j.t.root) {
        j.reason = Syntax;
        j.at = q.at(j.t.error);
        j.t.count = j.t.root = 0;
        return;
    }
    signature(q, w.scope, b, j);
}
DEVICE void compile(Resolve q, Workspace &w, U b) {
    if (q.a.out.error != ~Wide(0) || b > q.a.out.bodies)
        return;
    auto &j = w.jobs[b];
    if (j.reason)
        return;
    closure(q, b, w);
    if (j.t.count >= Limit) {
        j.reason = Capacity;
        j.at = q.a.out.body[b].symbol_at;
        return;
    }
    Checker{q, w, j, j.t}.check();
    if (!j.reason)
        Lower{j, q}.run();
    if (!j.reason)
        Code{j, nullptr, 0, 0}.run();
}
#ifdef __CUDACC__
__global__ void declarations(const Source *s, Arena *a, Workspace *w) {
    if (a->out.error == ~Wide(0))
        indexName(Resolve{{{*s, *a}}}, blockIdx.x * blockDim.x + threadIdx.x + 1, w->scope);
}
__global__ void expressions(const Source *s, Arena *a, Workspace *w) {
    buildTree(Resolve{{{*s, *a}}}, *w, blockIdx.x + 1);
}
__global__ void typedMir(const Source *s, Arena *a, Workspace *w) {
    compile(Resolve{{{*s, *a}}}, *w, blockIdx.x + 1);
}
__global__ void offsets(const Arena *a, Workspace *w, Reply *r) { layout(*a, *w, *r); }
__global__ void artifact(const Source *s, Arena *a, Workspace *w, Reply *r) {
    publish(Resolve{{{*s, *a}}}, *w, *r, blockIdx.x + 1, threadIdx.x, blockDim.x);
}
#endif
struct Pipeline : Driver {
    static constexpr size_t scratch() { return Driver::scratch() + sizeof(Workspace) + sizeof(Reply); }
#ifdef __CUDACC__
    Workspace *w;
    Reply *r;
    Pipeline() {
        indexed = true;
        check(cudaMalloc(&w, sizeof(Workspace)));
        check(cudaMalloc(&r, sizeof(Reply)));
    }
    ~Pipeline() {
        cudaFree(r);
        cudaFree(w);
    }
    void run(const Source &s, Reply &result) {
        process(s, [&](Source *src, Arena *a) {
            check(cudaMemsetAsync(r, 0, sizeof(Reply)));
            check(cudaMemsetAsync(&w->scope, 0, sizeof(Scope)));
            declarations<<<(s.start[Files] + Tile - 1) / Tile, Tile>>>(src, a, w);
            expressions<<<MaxBodies, 1>>>(src, a, w);
            typedMir<<<MaxBodies, 1>>>(src, a, w);
            offsets<<<1, Tile>>>(a, w, r);
            artifact<<<MaxBodies, 32>>>(src, a, w, r);
            check(cudaGetLastError());
            check(cudaMemcpy(&result, r, sizeof(Reply), cudaMemcpyDeviceToHost));
        });
    }
#else
    std::unique_ptr<Workspace> w{new Workspace};
    Pipeline() { indexed = true; }
    void run(const Source &s, Reply &result) {
        process(s, [&](const Source *src, Arena *a) {
            std::memset(&result, 0, sizeof(Reply));
            Resolve q{{{*src, *a}}};
            w->scope = {};
            if (a->out.error == ~Wide(0))
                for (U k = 1; k <= q.n(); ++k)
                    indexName(q, k, w->scope);
            for (U b = 1; b <= a->out.bodies; ++b)
                buildTree(q, *w, b);
            for (U b = 1; b <= a->out.bodies; ++b)
                compile(q, *w, b);
            layout(*a, *w, result);
            for (U b = 1; b <= a->out.bodies; ++b)
                publish(q, *w, result, b, 0, 1);
        });
    }
#endif
};
} // namespace front
int main(int argc, char **argv) { return runSource<front::Pipeline, front::Reply>(argc, argv); }
