#define GRAPH_SOURCE_LIBRARY
#include "../lexer-shared-bodies/worker.cu"
#include "lexer.hpp"

namespace source_graph {
using namespace syntax;
struct Compiler : split::Split {
#ifndef __CUDACC__
    graph::Response response;
#endif
};
Compiler *create() { return new Compiler; }
size_t lexer_bytes() { return Compiler::scratch() + sizeof(Source); }
void destroy(Compiler *c) { delete c; }

DEVICE bool publish_interface(Resolve q, graph::Module &g, const graph::Response &r, Exports &api,
                              Product &out) {
    auto &lib = r.object;
    out.owners = lib.inventory.bodies;
    out.accepted = lib.symbols;
    out.words = lib.words;
    if (lib.inventory.error != ~Wide(0) || lib.error || !lib.bytes || !out.owners ||
        out.owners > MaxBodies || lib.symbols != out.owners || lib.words > front::Text ||
        lib.imports[out.owners] != 2 || g.names.count > MaxBodies || g.scope.count > MaxBodies)
        return false;
    auto span = [&](U t) { return Span{q.at(t), q.a.tokens[t].len}; };
    U record = 0, factory = 0;
    for (U i = 1; i <= out.owners; i++) {
        const auto &sig = r.signatures[i];
        const auto &b = lib.inventory.body[i];
        if (b.file || b.kind != Function || sig.count != 4 ||
            flow::term(sig, 2) != graph::IteratorItem)
            continue;
        if (factory || sig.error || sig.arity != 1 || flow::term(sig, 0) != graph::SharedRef ||
            flow::term(sig, 1) != graph::StringSlice || flow::term(sig, 3) != graph::RowType ||
            !q.word(b.symbol - 2, "pub") || !q.word(b.symbol - 1, "fn"))
            return false;
        factory = i;
        record = sig.types[3].origin;
        api.factory = span(b.symbol);
        out.factory = Lexer + 4 * lib.summary[i].word;
    }
    if (!factory)
        return false;
    U fields = 0;
    for (U i = 0; i < g.names.count; i++) {
        U t = g.names.items[i];
        if (q.word(t, "struct") && q.at(t + 1) == record && q.word(t - 1, "pub") &&
            q.kind(t + 2) == '{')
            fields = t + 3;
    }
    if (!fields || !q.word(fields, "pub") || q.kind(fields + 2) != ':' ||
        q.kind(fields + 4) != ',' || !q.word(fields + 5, "pub") || q.kind(fields + 7) != ':' ||
        !q.word(fields + 8, "usize") || q.kind(fields + 9) != ',' || q.kind(fields + 10) != '}')
        return false;
    api.kind = span(fields + 1);
    api.len = span(fields + 6);
    auto ty = graph::nominal(q, g.scope, fields + 3);
    if (!ty)
        return false;
    auto shape = graph::get(g, ty - front::EnumBase);
    if (!shape || shape->error || !q.word(shape->name - 2, "pub") ||
        !graph::supports(*shape, graph::EqualTrait) || shape->variants > 96)
        return false;
    api.enumeration = span(shape->name);
    api.count = shape->variants;
    for (U i = 0; i < api.count; i++) {
        auto v = shape->arm[i];
        api.variants[i] = v.begin == v.end ? span(v.name) : Span{};
    }
    U mask = 0;
    for (U i = 0; i < 2; i++) {
        auto e = lib.elf.relocations[i];
        U key = U(e[1] >> 32) - lib.symbols - 1;
        if (key >= 2 || U(e[1]) != 283 || e[2] || e[0] % 4 || e[0] / 4 >= lib.words ||
            lib.elf.text[e[0] / 4] != 0x94000000)
            return false;
        api.imports[i] = key;
        api.sites[i] = U(e[0]);
        mask |= 1u << key;
    }
    return mask == 3;
}

#ifdef __CUDACC__
__global__ void export_lexer(const Source *src, Arena *arena, graph::Module *g,
                             const graph::Response *r, Exports *api, Product *out) {
#ifdef GRAPH_OWNER_POOL
    if (arena->pending.count > MaxBodies) {
        if (!threadIdx.x && !blockIdx.x) {
            api->ready = 0;
            out->owners = arena->pending.count;
        }
        return;
    }
#endif
    if (!threadIdx.x && !blockIdx.x)
        api->ready = publish_interface(Resolve{{{*src, *arena}}}, *g, *r, *api, *out);
    if (!r->object.error && r->object.inventory.error == ~Wide(0))
        for (U i = blockDim.x * blockIdx.x + threadIdx.x; i < r->object.words && i < front::Text;
             i += blockDim.x * gridDim.x)
            out->image[Lexer / 4 + i] = r->object.elf.text[i];
}
void compile(Compiler *c, Source *src, U n, Exports *api, Product *out) {
    c->processDevice(src, n, [&](Source *s, Arena *a) { c->enqueue(s, a, n); });
    export_lexer<<<64, 128>>>(src, c->a, c->g, c->r, api, out);
    check(cudaGetLastError());
}
#else
void compile(Compiler *c, Source *src, U, Exports *api, Product *out) {
    c->run(*src, c->response);
#ifdef GRAPH_OWNER_POOL
    if (c->data->pending.count > MaxBodies) {
        api->ready = 0;
        out->owners = c->data->pending.count;
        return;
    }
#endif
    api->ready = publish_interface(Resolve{{{*src, *c->data}}}, *c->g, c->response, *api, *out);
    if (api->ready)
        std::memcpy(out->image + Lexer / 4, c->response.object.elf.text, out->words * 4);
}
#endif
} // namespace source_graph
