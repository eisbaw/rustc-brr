#include "object.hpp"
#include "../whole-memory/select.hpp"
#include "../typed-mir/optimize.hpp"
#include <cuda_runtime.h>
#include "../source-queries/eval.hpp"
#include "../whole-instances/specialize.hpp"
#include "../source-types/instantiate.hpp"
#include "../whole-lexer/compile.hpp"
#include "../device-ssa/optimize.hpp"
#ifdef GPU_GRAPH_CODEGEN
#include "../graph-codegen/expand.hpp"
#endif
#include "../source-unicode/lower.hpp"
#include "../source-programs/constant.hpp"
#include "../source-executable/executable.hpp"
#include "../source-scan/scan.cuh"
#include "../cold-executable/pack.cuh"

#define CUDA(expr)                                                                                 \
    do {                                                                                           \
        cudaError_t status = (expr);                                                               \
        if (status != cudaSuccess)                                                                 \
            { fprintf(stderr, "CUDA %s: %s\n", #expr, cudaGetErrorString(status)); _Exit(1); }                                                      \
    } while (0)
#include "../whole-batch/arena.hpp"
#ifdef GPU_COMPILER_PIE
#include "../program-linked/fused.hpp"
#ifdef GPU_GRAPH_XID
#include "../graph-parallel/schedule.cuh"
#include "../graph-tables/schedule.hpp"
#endif
#endif
// Final publication only. The output size stays on device until the ELF is complete.
// On GB10 these mapped host pages support direct coalesced writes.
__global__ void publish(const Object *obj, unsigned char *dest, const Counts *counts,
                        size_t capacity, const hir::Status *error, const U *num_ops, U num_sizes,
                        const ssa::Counts *stats, size_t counters) {
    if (stats && !blockIdx.x && !threadIdx.x)
        *reinterpret_cast<ssa::Counts *>(dest + capacity + counters) = *stats;
    if (counts && !blockIdx.x && !threadIdx.x) {
        *reinterpret_cast<Counts *>(dest + capacity) = *counts;
        if (error && num_ops)
            for (U i = 0; i < num_sizes; ++i)
                reinterpret_cast<U *>(dest + capacity + sizeof(Counts))[i] = num_ops[i];
    }
    if (error && *error != ~0ull) {
        if (!blockIdx.x && !threadIdx.x) {
            U *response = reinterpret_cast<U *>(dest);
            response[0] = 16;
            response[1] = 0;
            response[2] = hir::Diagnostic;
            response[3] = *error & 255;
            response[4] = U(*error) >> 8;
            response[5] = U(*error >> 32);
        }
        return;
    }
    auto src = reinterpret_cast<const unsigned char *>(obj);
    for (U i = blockDim.x * blockIdx.x + threadIdx.x; i < obj->size + 8;
         i += gridDim.x * blockDim.x)
        dest[i] = src[i];
}
#ifndef WHOLE_VERSION
#error "Use build.sh so the worker is tied to the native source digest"
#endif

struct Result {
    const Object *obj;
    Wide request, digest;
};
Result compile(Arena &arena, std::vector<U> &words, U flags, Wide nonce = 0) {
#ifdef GPU_COMPILER_PIE
    linked::Job job(words);
#endif
    Header h;
    memcpy(&h,words.data(),sizeof(h));
    if (h.words != words.size()) fail("wrong word count");
    U packing_limit = cold::packing_limit();
    if (packing_limit && (!arena.base || h.magic != program_native::Magic))
        fail("compact scratch requires a resident SRC6 request");
    auto stream = arena.stream;
    arena.cursor = 0;
    size_t bytes = words.size() * 4;
    if (h.magic == constants::Magic) {
        source::Limits limits(h);
        if (h.ops != 32)
            fail("constant namespace");
        auto *raw = arena.device<U>(words.size());
        auto *tokens = arena.device<source::Token>(limits.bytes);
        if (!arena.base)
            arena.map(sizeof(Object));
        auto *staged = words.data();
        if (arena.base) {
            staged = arena.staging;
            memcpy(staged, words.data(), bytes);
        }
        CUDA(cudaMemcpyAsync(raw, staged, bytes, cudaMemcpyHostToDevice, stream));
        source::lex_lines<<<(limits.bytes + 255) / 256, 256, 0, stream>>>(
            reinterpret_cast<const char *>(raw + 14), limits.bytes, tokens);
        CUDA(cudaGetLastError());
        constants::export_literal<<<1, 1, 0, stream>>>(raw, tokens,
                                                       reinterpret_cast<U *>(arena.mapped));
        CUDA(cudaGetLastError());
        CUDA(cudaStreamSynchronize(stream));
        auto *obj = reinterpret_cast<Object *>(arena.reply);
#ifdef GPU_GRAPH_XID
        if (obj->size == 56) graph_store::keep(2, nullptr, &obj->header, obj->size);
#endif
        return {obj, digest(words.data(), bytes), digest(&obj->header, obj->size)};
    }
    bool bundled = h.magic == bundle::Magic;
    bundle::Catalog *catalog = nullptr;
    bool templates = h.magic == types::Magic;
    types::Program *program = nullptr;
    bool library = h.magic == source::LibraryMagic || templates;
    if (library && h.ops != 32) fail("source namespace");
    bool executable = h.magic == program_native::Magic;
    auto *entry = executable ? arena.device<program_native::Entry>(1) : nullptr;
    bool source_mode = h.magic == source::SourceMagic || library || executable;
    bool from_hir = h.magic == hir::Magic || source_mode;
    source::Limits limits;
    source::Token *tokens = nullptr;
    source::Symbols *symbols = nullptr;
    source::Context *contexts = nullptr;
    source_scan::Tile *tiles = nullptr;
    U tile_count = 0;
    if (bundled) {
        if (h.ops != 32) fail("bundle namespace");
        limits = source::Limits(h);
        catalog = arena.device<bundle::Catalog>(1);
        tokens = arena.device<source::Token>(limits.bytes);
#ifdef GPU_GRAPH_XID
        if (graph_tables::enabled())
            CUDA(cudaMemsetAsync(tokens, 0, limits.bytes * sizeof(*tokens), stream));
#endif
        CUDA(cudaMemsetAsync(catalog, 0, sizeof(*catalog), stream));
        h = {Typed, bundle::Words, bundle::MaxItems, bundle::MaxOps * bundle::MaxItems, 1, 0};
    }
    if (source_mode) {
        limits = source::Limits(h);
        const char *scan = executable ? getenv("GPU_SOURCE_SCAN") : nullptr;
        if (scan && !strcmp(scan, "1")) {
            tile_count = (limits.bytes + source_scan::TileBytes - 1) / source_scan::TileBytes;
            if (tile_count > source::Threads) fail("source scan tile limit");
            tiles = arena.device<source_scan::Tile>(tile_count);
        }
        if (templates) {
            program = arena.device<types::Program>(1);
            CUDA(cudaMemsetAsync(program, 0, sizeof(types::Program), stream));
            limits.tree_words += types::MetaWords;
            limits.output += types::MetaWords * 4;
        }
        h = {hir::Magic, limits.tree_words, limits.items, limits.nodes, 0, 0};
        tokens = arena.device<source::Token>(limits.bytes);
        if (!templates) symbols = arena.device<source::Symbols>(1);
        contexts = arena.device<source::Context>(h.items * source::Depth);
    }
    bool instantiate = h.magic == instances::Magic;
    Wide request = digest(words.data(), bytes);
    instances::Key *keys = nullptr;
    U scratch = 0;
    bool wide_mir = h.magic == WideMir;
    size_t capacity = bundled ? 1024 * 1024 : source_mode ? limits.output : wide_mir ? wide::validate({words.data()}) :
                      instantiate ? instances::validate({words.data()}, scratch) :
                      from_hir ? hir::validate({words.data()}) : validate({words.data()}, words.size());
    if (arena.base) capacity = std::min(capacity, size_t(ipc::Limit));
    auto packet_words = from_hir ? hir::words(h) : h.words + scratch;
#ifdef GPU_COMPILER_PIE
    if (job.enabled()) {
        request = job.digest;
        bytes = job.bytes();
        packet_words = bytes / 4;
        capacity = ipc::Limit;
    }
#endif
    auto *input = arena.device<U>(packet_words);
    U *upload = from_hir ? input + hir::prefix(h.items) : input;
    U *raw = (source_mode || bundled) ? arena.device<U>(words.size()) : upload;
    U num_sizes = source_mode ? 3 : 1;
    hir::Status *error = nullptr;
    hir::Frame *frames = nullptr;
    U *num_ops = nullptr;
    U nodes = h.ops;
    if (from_hir) {
        error = arena.device<hir::Status>(1);
        frames = arena.device<hir::Frame>(nodes);
        num_ops = arena.device<U>(num_sizes);
        h.ops = hir::capacity(nodes, h.items);
        h.magic = Typed;
        h.cgus = 1;
    }
    if (bundled) {
        error = arena.device<hir::Status>(1);
        CUDA(cudaMemsetAsync(input, 0, (6 + 12 * h.items) * sizeof(U), stream));
    }
    if (instantiate) {
        keys = arena.device<instances::Key>(h.items);
        error = arena.device<hir::Status>(1);
        // Reserve disjoint device-only outputs beyond the uploaded template region.
        h.magic = words[0] = Typed;
        words[1] += scratch;
    }
    bool regalloc = !(flags & ipc::Stack);
    auto policy = (flags & ipc::PassBits) >> ipc::PassShift;
    bool observe = policy || (flags & ipc::Probe);
    if (observe && ((h.magic != Typed && !wide_mir) || (flags & (ipc::NoOpt|ipc::Stack))))
        fail("SSA requires typed or wide optimization and register allocation");
    // Reserve by source length. A denser crate must pass the device scan
    // before either scratch array is accessed. No host count round trip.
    U scratch_ops = h.ops;
#ifdef GPU_GRAPH_CODEGEN
    bool expand_graph = wide_mir && (policy & ssa::Calls);
    if (expand_graph) scratch_ops = expand::fragments(h);
#endif
    if (packing_limit)
        scratch_ops = std::min(h.ops, std::min(limits.bytes / 6 + 512u, packing_limit));
    auto *live = regalloc && !wide_mir ? arena.device<alloc::Block>(scratch_ops) : nullptr;
    auto *pieces = arena.device<SectionPiece>(h.items);
    bool memory = memory_mode(h.magic), typed = h.magic == Typed || wide_mir;
    auto *code =
        arena.device<unsigned char>(scratch_ops * (memory ? sizeof(MemoryFragment) : sizeof(Fragment)));
    auto *output = reinterpret_cast<Object *>(arena.device<unsigned char>(capacity));
    Image image{input, error, &output->fragment_overflow};
    image.policy = policy;
    image.stats = observe ? arena.device<ssa::Counts>(1) : nullptr;
    auto *summaries = !wide_mir && (policy & ssa::Calls) ? arena.device<Ins>(h.items) : nullptr;
    if (image.stats) CUDA(cudaMemsetAsync(image.stats, 0, sizeof(ssa::Counts), stream));
    bool early = h.magic == Early || typed;
    U plan_threads = (flags & ipc::SerialPlan) ? 1 : LayoutThreads;
    Counts *counts = early ? arena.device<Counts>(1) : nullptr;
    Flow *space = h.magic == Early ? arena.device<Flow>(h.ops) : nullptr;
    size_t counters = early ? sizeof(Counts) : 0;
    if (early)
        CUDA(cudaMemsetAsync(counts, 0, counters, stream));
    if (from_hir) counters += num_sizes * sizeof(U);
    size_t base_counters = counters;
    if (observe) counters += sizeof(ssa::Counts);
    if (!arena.base) arena.map(capacity + counters);
    auto *reply = arena.reply, *mapped = arena.mapped;
    auto &ev = arena.ev;
    CUDA(cudaMemsetAsync(output, 0, sizeof(Object), stream));
    if (error) CUDA(cudaMemsetAsync(error, 255, sizeof(*error), stream));
    if (num_ops) CUDA(cudaMemsetAsync(num_ops, 0, num_sizes * sizeof(U), stream));
    if (source_mode) {
        CUDA(cudaMemsetAsync(upload, 0, sizeof(Header), stream));
        CUDA(cudaMemsetAsync(tokens, 0, limits.bytes * sizeof(source::Token), stream));
    }
    auto *staged = words.data();
#ifdef GPU_COMPILER_PIE
    pie::Inputs runtime{};
    if (job.enabled()) {
        staged = job.frame.data() + 6;
        runtime = linked::inputs(job, raw);
    }
#endif
    CUDA(cudaEventRecord(ev[0], stream));
    if (arena.base) {
        memcpy(arena.staging, staged, bytes);
        staged = arena.staging;
    }
    CUDA(cudaMemcpyAsync(raw, staged, bytes, cudaMemcpyHostToDevice, stream));
    CUDA(cudaEventRecord(ev[1], stream));
    if (bundled) {
        const auto *text = reinterpret_cast<const char *>(raw + 14);
        bundle::frame<<<1, 1, 0, stream>>>(text, limits.bytes, catalog, error);
        CUDA(cudaGetLastError());
        bundle::lex_files<<<(limits.bytes + 255)/256, 256, 0, stream>>>(text, limits.bytes, tokens, catalog, error);
        CUDA(cudaGetLastError());
#ifdef GPU_GRAPH_XID
        if (graph_tables::enabled()) {
            if (grouped::delay())
                fail("select either grouped or indexed modules");
            graph_tables::enqueue(arena, raw, tokens, catalog, input, error, limits.bytes, nonce);
        } else if (unsigned us = grouped::delay()) {
            grouped::enqueue(arena, {raw, tokens, catalog, input, error}, nonce, us);
        } else
#endif
        {
            bundle::resolve_modules<<<1, 1, 0, stream>>>(text, tokens, catalog, error);
            CUDA(cudaGetLastError());
            bundle::lower_bundle<<<1, 32, 0, stream>>>(raw, tokens, catalog, input, error);
            CUDA(cudaGetLastError());
        }
    }
    if (instantiate) {
        instances::discover<<<1, 128, 0, stream>>>(image, keys, error);
        CUDA(cudaGetLastError());
        instances::specialize<<<h.items, 128, 0, stream>>>(input, h.words, h.items, keys, error);
        CUDA(cudaGetLastError());
        instances::check_typed<<<(h.items+63)/64, 64, 0, stream>>>(input, error);
        CUDA(cudaGetLastError());
    }
    if (source_mode) {
        auto *text = reinterpret_cast<const char *>(raw + 6) + words[3];
        source::lex_lines<<<(limits.bytes + 255) / 256, 256, 0, stream>>>(text, limits.bytes, tokens, templates || executable);
        CUDA(cudaGetLastError());
        if (executable) {
            program_native::parse_entry<<<1, 1, 0, stream>>>(text, tokens, limits.bytes, entry, error);
            CUDA(cudaGetLastError());
        }
        if (templates) {
            types::index_items<<<1, 1, 0, stream>>>(raw, tokens, program, limits, error);
            CUDA(cudaGetLastError());
            types::instantiate_source<<<1, types::Max, 0, stream>>>(raw, tokens, program, upload, contexts, limits, error);
        } else {
            if (tiles) {
                source_scan::mark_tiles<<<tile_count, source::Threads, 0, stream>>>(
                    text, tokens, limits.bytes, tiles);
                CUDA(cudaGetLastError());
                source_scan::catalog_tiles<<<1, source::Threads, 0, stream>>>(
                    raw, tokens, symbols, upload, limits, error, tiles);
            } else
                source::catalog<<<1, source::Threads, 0, stream>>>(raw, tokens, symbols, upload, limits, error);
            CUDA(cudaGetLastError());
            source::evaluate_constants<<<1, source::Threads, 0, stream>>>(raw, tokens, symbols, upload, contexts, limits, error);
            CUDA(cudaGetLastError());
            source::parse_bodies<<<(h.items + 63) / 64, 64, 0, stream>>>(raw, tokens, symbols, upload, contexts, limits, error);
        }
        CUDA(cudaGetLastError());
        if (tiles)
            source_scan::seal_offsets<<<1, source::Threads, 0, stream>>>(upload, limits, error, num_ops);
        else
            source::seal<<<1, 1, 0, stream>>>(upload, limits, error, num_ops);
        CUDA(cudaGetLastError());
        if (executable) {
            program_native::resolve_entry<<<1, 1, 0, stream>>>(text, tokens, limits.bytes, symbols,
                                                                upload, entry, error);
            CUDA(cudaGetLastError());
        }
    }
    auto lowered = ev[7];
    if (from_hir) {
        hir::compile<<<(h.items + 63) / 64, 64, 0, stream>>>({upload}, input, frames, error, num_ops,
                                                    source_mode ? hir::prefix(h.items) : 0,
                                                    templates ? program->layouts : nullptr);
        CUDA(cudaGetLastError());
        CUDA(cudaEventRecord(lowered, stream));
    }
#ifdef GPU_GRAPH_CODEGEN
    if (expand_graph) {
        U *expanded = arena.device<U>(expand::words(h));
        CUDA(cudaMemcpyAsync(expanded, input, 4ull*h.words, cudaMemcpyDeviceToDevice, stream));
        expand::inlineGraph<<<h.items,64,0,stream>>>(image,expanded,image.stats);
        CUDA(cudaGetLastError());
        image.p = input = expanded;
    }
#endif
    if (wide_mir && !(flags & ipc::NoOpt)) {
        wide::simplify<<<h.items, 128, 0, stream>>>(image, input, counts);
        CUDA(cudaGetLastError());
    } else if (typed && !(flags & ipc::NoOpt)) {
        typed::optimize<<<h.items, 128, 0, stream>>>(image, input, counts);
        CUDA(cudaGetLastError());
    } else if (h.magic == Early) {
        optimize<<<h.items, 128, 0, stream>>>(input, space, counts);
        CUDA(cudaGetLastError());
    }
    if (summaries) {
        ssa::summaries<<<(h.items+127)/128, 128, 0, stream>>>(image,summaries);
        CUDA(cudaGetLastError());
    }
    if (policy & (ssa::Loops | ssa::Scalars | ssa::Schedule) || summaries) {
        ssa::transform<<<h.items,128,0,stream>>>(image,input,summaries);
        CUDA(cudaGetLastError());
    }
    CUDA(cudaEventRecord(ev[2], stream));
    if (packing_limit) {
        cold::pack_offsets<<<1, source::Threads, 0, stream>>>(input, h.items, scratch_ops, error);
        CUDA(cudaGetLastError());
    }
    if (wide_mir)
        wide::lower_wide<<<h.items, 128, 0, stream>>>(image, reinterpret_cast<MemoryFragment *>(code), pieces, regalloc);
    else if (memory)
        lower_memory<<<h.items, 128, 0, stream>>>(image, reinterpret_cast<MemoryFragment *>(code), pieces, live);
    else
        lower<<<h.items, 128, 0, stream>>>(image, reinterpret_cast<Fragment *>(code), pieces, live);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[3], stream));
    if (executable)
        program_native::plan_executable<<<1, plan_threads, 0, stream>>>(image, pieces, output, capacity, entry);
    else
        plan<<<1, plan_threads, 0, stream>>>(image, pieces, output, capacity);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[4], stream));
    if (executable)
        program_native::link_executable<<<h.items, 128, 0, stream>>>(
            image, pieces, reinterpret_cast<MemoryFragment *>(code), output, error);
    else if (memory)
        write_object<<<h.items, 128, 0, stream>>>(image, pieces, reinterpret_cast<MemoryFragment *>(code),
                                       output);
    else
        write_object<<<h.items, 128, 0, stream>>>(image, pieces, reinterpret_cast<Fragment *>(code), output);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[5], stream));
#ifdef GPU_COMPILER_PIE
    if (job.enabled()) linked::finish(arena, runtime, output, capacity);
#endif
    publish<<<min(h.ops, 1024u), 256, 0, stream>>>(output, mapped, counts, capacity, error, num_ops, num_sizes, image.stats, base_counters);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[6], stream));
    CUDA(cudaEventSynchronize(ev[6]));
    float ms[6];
    for (int i = 0; i < 6; i++)
        CUDA(cudaEventElapsedTime(&ms[i], ev[i], ev[i + 1]));
    if (from_hir) {
        float check_ms;
        CUDA(cudaEventElapsedTime(&check_ms, ev[1], lowered));
        U reserved = scratch_ops;
        memcpy(&h.ops, reply + capacity + sizeof(Counts), sizeof(U));
        if (source_mode) {
            U *sizes = reinterpret_cast<U *>(reply + capacity + sizeof(Counts));
            nodes = sizes[2];
            fprintf(stderr, "GPU source active=%u bytes=%u slots=%u\n", sizes[1], limits.bytes, h.items);
        }
        fprintf(stderr, "GPU HIR nodes=%u functions=%u grid=%u lanes=64 mir_ops=%u "
                "reserved_ops=%u check_lower_ms=%.6f\n",
                nodes, h.items, (h.items + 63) / 64, h.ops, reserved, check_ms);
    }
    const auto *obj = reinterpret_cast<const Object *>(reply);
    if (instantiate) {
        if (obj->size == 16) {
            U *diagnostic = reinterpret_cast<U *>(reply + 8);
            fprintf(stderr, "instance specialization rejected symbol=%u code=%u\n",
                    diagnostic[3], diagnostic[1]);
            fail("invalid instance graph or typed template");
        }
        fprintf(stderr, "GPU specialized grid=%u lanes=128 scratch_words=%u\n", h.items, scratch);
    }
    if (obj->fragment_overflow)
        fail("native fragment capacity");
    if (!obj->size || obj->size > capacity - 8)
        fail("object capacity");
    Counts stats{};
    if (early) {
        memcpy(&stats, reply + capacity, sizeof(stats));
        if (stats.rejected)
            fail("unproven reachable assertion");
    }
    if (observe) {
        ssa::Counts s;
        memcpy(&s,reply+capacity+base_counters,sizeof(s));
        fprintf(stderr, "GPU ssa mask=%u inlined=%u promoted=%u propagated=%u erased=%u "
                "threaded=%u reduced=%u fallthrough=%u reordered=%u direct=%u spills=%u "
                "frames=%u largest=%u extra_bytes=%zu nonce=%llu request=%016llx\n",
                policy,s.inlined,s.promoted,s.propagated,s.erased,s.threaded,s.reduced,
                s.fallthrough,s.reordered,s.direct,s.spills,s.frame,s.largest,
                sizeof(s)+(summaries ? h.items*sizeof(Ins):0),
                (unsigned long long)nonce, (unsigned long long)request);
    }
#ifdef GPU_GRAPH_XID
    if (bundled && obj->size != 16)
        graph_store::keep(1, &output->header, &obj->header, obj->size);
#endif
    Wide receipt[] = {request, digest(&obj->header, obj->size)};
    fprintf(stderr,
            "GPU whole cgus=%u items=%u ops=%u grid=%u threads=128 upload=%zu reserved=%zu "
            "readback=%zu elf=%u plan_threads=%u folded=%u copies=%u branches=%u proved=%u "
            "dead=%u unreachable=%u fallthrough=%u locals=%u packed=%u blocks=%u "
            "removed_blocks=%u reductions=%u regalloc=%u times_ms=%.6f,%.6f,%.6f,%.6f,%.6f,%.6f\n",
            (h.cgus & 0x7fffffffu), h.items, h.ops, h.items, bytes, capacity,
            obj->size + 8 + counters, obj->size, plan_threads, stats.folded, stats.copies,
            stats.branches, stats.proved, stats.dead, stats.unreachable, stats.fallthrough,
            stats.locals, stats.packed, stats.blocks, typed ? 0u : stats.removed_blocks,
            typed ? stats.reductions : 0u, unsigned(regalloc), ms[0], ms[1], ms[2], ms[3], ms[4],
            ms[5]);
    return {obj, receipt[0], receipt[1]};
}
#include "../whole-batch/entry.hpp"
