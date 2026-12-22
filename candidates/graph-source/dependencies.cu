// Device-only Unicode source to object and relocation, plus the literal export.
// The same lowering and code selection run on the matched CPU control.
#ifndef __CUDACC__
#include "../source-flat-cpu/lane.hpp"
#else
#include <cuda_runtime.h>
#endif
#include "../source-programs/constant.hpp"
#include "../source-unicode/lower.hpp"
#include "../typed-mir/optimize.hpp"
#include "../whole-backend/object.hpp"
#include "../whole-memory/select.hpp"
#include "frame.hpp"
#ifdef __CUDACC__
#define CUDA(expr)                                                                                 \
    do {                                                                                           \
        auto err = (expr);                                                                         \
        if (err != cudaSuccess)                                                                    \
            throw std::runtime_error(cudaGetErrorString(err));                                     \
    } while (0)
#define GRAPH_SOURCE_LIBRARY
#endif
#include "../graph-tables/schedule.hpp"
#ifdef GRAPH_IDENTIFIERS
#include "../graph-ident/index.cuh"
#endif

namespace source_graph {
constexpr U ObjBytes = 131072, Ops = bundle::MaxItems * bundle::MaxOps;
struct Workspace {
    hir::Status error;
    bundle::Catalog catalog;
    Counts counts;
    U constant[16];
    source::Token literals[256], tokens[BundleBytes];
    U mir[bundle::Words], index[4 * BundleBytes + 1];
    graph_tables::Rank tiles[BundleBytes / graph_tables::Tile];
    alloc::Block live[Ops];
    SectionPiece pieces[bundle::MaxItems];
    MemoryFragment code[Ops];
    alignas(16) unsigned char storage[ObjBytes];
};
size_t dependency_bytes() { return sizeof(Workspace); }

__device__ bool named(const char *text, const source::Token *tokens, U pos, const char *name) {
    source::Cursor reader{text, tokens, pos, pos + tokens[pos].len};
    return reader.is(name);
}
__global__ void export_names(const Inputs *in, Workspace *w, Object *obj, Product *out) {
    auto &cat = w->catalog;
    if (w->constant[0] != 56 || w->constant[13] != 4 || w->constant[15]) {
        out->xid_error = 1;
        return;
    }
    out->bias = w->constant[14];
    out->name = w->constant[11];
    out->length = w->constant[12];
    if (w->error != ~0ull || !obj->size || obj->size > ObjBytes - 8 || obj->fragment_overflow ||
        w->counts.rejected || cat.methods != 2 || !cat.count) {
        out->xid_error = 2;
        return;
    }
    auto &sh = obj->sections;
    if (sh[Text].sh_size > Tables - Xid || sh[Data].sh_size > Capacity - Tables ||
        !sh[Data].sh_size || !sh[Text].sh_size || (sh[Text].sh_size | sh[Data].sh_size) % 4) {
        out->xid_error = 3;
        return;
    }
    auto s = reinterpret_cast<const char *>(in->xid + 14);
    if (!named(s, w->tokens, cat.trait, "UnicodeXID")) {
        out->xid_error = 4;
        return;
    }
    for (U j = 0; j < cat.methods; j++) {
        U key = cat.defs[j].name;
        U id = named(s, w->tokens, key, "is_xid_start")      ? 0
               : named(s, w->tokens, key, "is_xid_continue") ? 1
                                                             : 2;
        if (id == 2 || out->address[id] || w->pieces[j].offset >= sh[Text].sh_size) {
            out->xid_error = 5;
            return;
        }
        out->address[id] = Xid + w->pieces[j].offset;
    }
    out->xid_items = cat.count;
    out->xid_bytes = sh[Text].sh_size;
    out->size = Tables + sh[Data].sh_size;
}
__global__ void sections(Object *obj, Product *out) {
    if (out->xid_error)
        return;
    for (U sec : {Text, Data}) {
        U offset = sec == Text ? Xid : Tables;
        auto src = reinterpret_cast<const U *>(obj->address(sec));
        U count = obj->sections[sec].sh_size / 4;
        for (U i = blockIdx.x * blockDim.x + threadIdx.x; i < count; i += blockDim.x * 32)
            out->image[offset / 4 + i] = src[i];
    }
}
__global__ void relink(Object *obj, Product *out) {
    if (out->xid_error)
        return;
    auto syms = reinterpret_cast<const Elf64_Sym *>(obj->address(Sym));
    for (U sec : {Rel, DataRel}) {
        U offset = sec == Rel ? Xid : Tables;
        auto rel = reinterpret_cast<const Elf64_Rela *>(obj->address(sec));
        for (U j = 0; j < obj->sections[sec].sh_size / sizeof(*rel); j++) {
            auto r = rel[j];
            U id = ELF64_R_SYM(r.r_info), kind = ELF64_R_TYPE(r.r_info);
            if (!id || id > out->xid_items || r.r_addend || r.r_offset % 4 ||
                r.r_offset + (sec == Rel ? 4 : 8) >
                    obj->sections[sec == Rel ? Text : Data].sh_size) {
                out->xid_error = 6;
                return;
            }
            auto symbol = syms[id];
            if ((symbol.st_shndx != Data && symbol.st_shndx != Text) ||
                symbol.st_value >= obj->sections[symbol.st_shndx].sh_size) {
                out->xid_error = 7;
                return;
            }
            U target = (symbol.st_shndx == Text ? Xid : Tables) + symbol.st_value;
            U pc = offset + r.r_offset;
            auto &ins = out->image[pc / 4];
            if (sec == DataRel && kind == R_AARCH64_ABS64) {
                ins = Base + target;
                out->image[pc / 4 + 1] = 0;
            } else if (sec != Rel) {
                out->xid_error = 8;
                return;
            } else if (kind == R_AARCH64_CALL26)
                ins = 0x94000000 | (((target - pc) >> 2) & 0x3ffffff);
            else if (kind == R_AARCH64_ADR_PREL_PG_HI21) {
                U delta = (target >> 12) - (pc >> 12);
                ins = (ins & 0x9f00001f) | ((delta & 3) << 29) | (((delta >> 2) & 0x7ffff) << 5);
            } else if (kind == R_AARCH64_ADD_ABS_LO12_NC)
                ins = (ins & ~(4095u << 10)) | ((target & 4095) << 10);
            else {
                out->xid_error = 9;
                return;
            }
            out->relocations++;
        }
    }
}

void dependencies(void *scratch, const Inputs *in, Product *out, U n, U cn, void *handle) {
    auto w = static_cast<Workspace *>(scratch);
    auto obj = reinterpret_cast<Object *>(w->storage);
    auto text = reinterpret_cast<const char *>(in->xid + 14);
    auto literal = reinterpret_cast<const char *>(in->bias + 14);
    Image x{w->mir, &w->error, &obj->fragment_overflow};
    auto index = graph_tables::storage(w->index, n);
#ifdef __CUDACC__
    auto stream = static_cast<cudaStream_t>(handle);
#define CLEAR(ptr, bytes) CUDA(cudaMemsetAsync(ptr, 0, bytes, stream))
    CUDA(cudaMemsetAsync(&w->error, 255, sizeof(w->error), stream));
#else
    (void)handle;
#define CLEAR(ptr, bytes) std::memset(ptr, 0, bytes)
    w->error = ~0ull;
#endif
    CLEAR(&w->catalog, sizeof(w->catalog));
    CLEAR(&w->counts, sizeof(w->counts));
    CLEAR(w->mir, (6 + 12 * bundle::MaxItems) * sizeof(U));
    CLEAR(w->tokens, n * sizeof(source::Token));
    CLEAR(w->literals, cn * sizeof(source::Token));
    CLEAR(obj, sizeof(Object));
#undef CLEAR
#ifdef __CUDACC__
    source::lex_lines<<<1, 256, 0, stream>>>(literal, cn, w->literals);
    constants::export_literal<<<1, 1, 0, stream>>>(in->bias, w->literals, w->constant);
    bundle::frame<<<1, 1, 0, stream>>>(text, n, &w->catalog, &w->error);
    U count = (n + 255) / 256;
    bundle::lex_files<<<count, 256, 0, stream>>>(text, n, w->tokens, &w->catalog, &w->error);
    using namespace graph_tables;
    countTiles<<<count, 256, 0, stream>>>(w->tokens, n, w->tiles);
    prefixTiles<<<1, 256, 0, stream>>>(w->tiles, count, index, n);
#ifdef GRAPH_IDENTIFIERS
    indexNames<<<count, 256, 0, stream>>>(text, w->tokens, n, w->tiles, index);
#else
    indexTokens<<<count, 256, 0, stream>>>(w->tokens, n, w->tiles, index);
#endif
    resolveIndexed<<<1, 1, 0, stream>>>(text, w->tokens, &w->catalog, &w->error, index);
    lowerBodies<<<MaxItems, 1, 0, stream>>>(in->xid, w->tokens, &w->catalog, w->mir, &w->error,
                                            index);
    lowerRows<<<TableLimit * BlocksPerTable, RowLanes, 0, stream>>>(
        text, w->tokens, &w->catalog, w->mir, &w->error, index, false);
    typed::optimize<<<MaxItems, 128, 0, stream>>>(x, w->mir, &w->counts);
    lower_memory<<<MaxItems, 128, 0, stream>>>(x, w->code, w->pieces, w->live);
    plan<<<1, LayoutThreads, 0, stream>>>(x, w->pieces, obj, ObjBytes);
    write_object<<<MaxItems, 128, 0, stream>>>(x, w->pieces, w->code, obj);
    export_names<<<1, 1, 0, stream>>>(in, w, obj, out);
    sections<<<32, 128, 0, stream>>>(obj, out);
    relink<<<1, 1, 0, stream>>>(obj, out);
    CUDA(cudaGetLastError());
#else
    blocks(cn, [&] { source::lex_lines(literal, cn, w->literals); });
    constants::export_literal(in->bias, w->literals, w->constant);
    bundle::frame(text, n, &w->catalog, &w->error);
    blocks(n, [&] { bundle::lex_files(text, n, w->tokens, &w->catalog, &w->error); });
    graph_tables::Rank rank{};
    for (U i = 0; i < n; ++i) {
        auto present = graph_tables::classify(w->tokens[i]);
        graph_tables::index_one(index, i, rank, present);
#ifdef GRAPH_IDENTIFIERS
        graph_tables::index_name(text, w->tokens, n, index, i);
#endif
        rank = graph_tables::add(rank, present);
    }
    index.squares[rank.squares] = n;
    bundle::resolve_one(text, w->tokens, &w->catalog, &w->error, &index);
    U items = w->catalog.count;
    for (U i = 0; i < items; i++)
        bundle::lower_one(in->xid, w->tokens, &w->catalog, w->mir, &w->error, i, &index);
    if (items)
        for (U t = 0; t < w->catalog.tables; t++) {
            const auto &d =
                w->catalog.defs[w->catalog.methods + w->catalog.searches + w->catalog.wrappers + t];
            for (U i = 0; i < min(index.entries(d), bundle::MaxRows + 1); i++)
                graph_tables::lower_row(text, w->tokens, w->catalog, index, w->mir, &w->error, t, i,
                                        false);
        }
    blocks(items, [&] { typed::optimize(x, w->mir, &w->counts); });
    blocks(items, [&] { lower_memory(x, w->code, w->pieces, w->live); });
    plan(x, w->pieces, obj, ObjBytes);
    blocks(items, [&] { write_object(x, w->pieces, w->code, obj); });
    export_names(in, w, obj, out);
    blocks(32, [&] { sections(obj, out); });
    relink(obj, out);
#endif
}
} // namespace source_graph
