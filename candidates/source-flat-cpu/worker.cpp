#include "lane.hpp"
#include "../whole-backend/object.hpp"
#include "../whole-memory/select.hpp"
#include "../typed-mir/optimize.hpp"
#include "../whole-instances/specialize.hpp"
#include "../source-types/instantiate.hpp"
#include "../source-queries/eval.hpp"
#include "../whole-lexer/compile.hpp"
#include "../device-ssa/optimize.hpp"
#ifdef GPU_GRAPH_CODEGEN
#include "../graph-codegen/expand.hpp"
#endif
#include "../source-unicode/lower.hpp"
#ifdef GPU_GRAPH_XID
#include "../graph-tables/schedule.hpp"
#endif
#include "../source-programs/constant.hpp"
#include "../source-executable/executable.hpp"
#include "../whole-batch/ipc.hpp"
#include <memory>

// Same bounded slot sizes as the GPU daemon. Pages are touched on demand.
// Direct invocations reserve enough virtual space for the full SRC2 capacity.
struct Arena {
    const size_t limit;
    const bool resident;
    std::unique_ptr<unsigned char, decltype(&free)> base;
    size_t cursor = 0;
    explicit Arena(size_t bytes = 0)
        : limit(bytes ? bytes : size_t(2) << 30), resident(bytes != 0),
          base(static_cast<unsigned char *>(std::aligned_alloc(256, limit)), free) {
        if (!base)
            fail("host arena allocation failed");
    }
    template <class T> T *allocate(size_t n) {
        size_t offset = (cursor + 255) & ~size_t(255);
        if (offset > limit || n > (limit - offset) / sizeof(T))
            fail("flat service arena exhausted");
        cursor = offset + n * sizeof(T);
        return reinterpret_cast<T *>(base.get() + offset);
    }
    void poison() { memset(base.get(), 0xa5, limit); }
    static void ready(int n, const char *mode, size_t bytes) {
        printf("ready slots=%d mode=%s device=0 pinned=0 host=%zu\n", n, mode, n * bytes);
    }
    void activate() {}
    void drain() {}
};

struct Result {
    const Object *obj;
    Wide request, digest;
};

// Alternate host schedule for the shared compiler. The count used to reserve
// scratch comes from the same frame validation and byte-derived bounds.
struct Compiler {
    Arena &arena;
    hir::Status error = ~0ull;
    U *input = nullptr;
    size_t capacity = 0;
    U ops = 0;
    Counts counts{};
    ssa::Counts stats{};
    bool executable = false;
    program_native::Entry entry{};

    void bundle_input(const U *raw, Header h, Wide nonce) {
        source::Limits limits(h);
        auto *text = reinterpret_cast<const char *>(raw + 14);
        bundle::Catalog catalog{};
        auto *tokens = arena.allocate<source::Token>(limits.bytes);
#ifdef GPU_GRAPH_XID
        if (graph_tables::enabled())
            memset(tokens, 0, limits.bytes * sizeof(*tokens));
#endif
        input = arena.allocate<U>(bundle::Words);
        memset(input, 0, (6 + 12 * bundle::MaxItems) * sizeof(U));
        bundle::frame(text, limits.bytes, &catalog, &error);
        blocks(limits.bytes,
               [&] { bundle::lex_files(text, limits.bytes, tokens, &catalog, &error); });
#ifdef GPU_GRAPH_XID
        if (graph_tables::enabled()) {
            graph_tables::compile_indexed(raw, tokens, catalog, input, &error, limits.bytes,
                                          arena.allocate<U>(4 * limits.bytes + 1), nonce);
        } else
#endif
        {
            bundle::resolve_modules(text, tokens, &catalog, &error);
            blocks(bundle::MaxItems,
                   [&] { bundle::lower_bundle(raw, tokens, &catalog, input, &error); });
        }
        capacity = ipc::Limit;
        ops = bundle::MaxItems * bundle::MaxOps;
    }

    void source_input(const U *raw, Header h) {
        bool templates = h.magic == types::Magic;
        source::Limits cap(h);
        if (templates) {
            cap.tree_words += types::MetaWords;
            cap.output += 4 * types::MetaWords;
        }
        auto *tokens = arena.allocate<source::Token>(cap.bytes);
        auto *stack = arena.allocate<source::Context>(cap.items * source::Depth);
        input =
            arena.allocate<U>(hir::words({hir::Magic, cap.tree_words, cap.items, cap.nodes, 0, 0}));
        auto *tree = input + hir::prefix(cap.items);
        memset(tree, 0, sizeof(Header));
        memset(tokens, 0, sizeof(*tokens) * cap.bytes);
        const char *text = reinterpret_cast<const char *>(raw + 6) + h.ops;
        blocks(cap.bytes, [&] { source::lex_lines(text, cap.bytes, tokens, templates || executable); });
        if (executable)
            program_native::parse_entry(text, tokens, cap.bytes, &entry, &error);
        source::Symbols *symbols = nullptr;
        types::Program *program = nullptr;
        if (templates) {
            program = arena.allocate<types::Program>(1);
            memset(program, 0, sizeof(*program));
            types::index_items(raw, tokens, program, cap, &error);
            types::instantiate_source(raw, tokens, program, tree, stack, cap, &error);
        } else {
            symbols = arena.allocate<source::Symbols>(1);
            source::catalog(raw, tokens, symbols, tree, cap, &error);
            source::evaluate_constants(raw, tokens, symbols, tree, stack, cap, &error);
            blocks(cap.items,
                   [&] { source::parse_bodies(raw, tokens, symbols, tree, stack, cap, &error); });
        }
        U sizes[3]{};
        source::seal(tree, cap, &error, sizes);
        if (executable)
            program_native::resolve_entry(text, tokens, cap.bytes, symbols, tree, &entry, &error);
        auto *frames = arena.allocate<hir::Frame>(cap.nodes);
        blocks(cap.items, [&] {
            hir::compile({tree}, input, frames, &error, sizes, hir::prefix(cap.items),
                         program ? program->layouts : nullptr);
        });
        capacity = cap.output;
        ops = hir::capacity(cap.nodes, cap.items);
    }

    void ingest(std::vector<U> &words, Wide nonce) {
        Header h;
        memcpy(&h, words.data(), sizeof(h));
        if (h.words != words.size())
            fail("wrong word count");
        if (h.magic == instances::Magic) {
            U scratch = 0;
            capacity = instances::validate({words.data()}, scratch);
            ops = h.ops;
            input = arena.allocate<U>(size_t(h.words) + scratch);
            memcpy(input, words.data(), h.words * sizeof(U));
            input[0] = Typed;
            input[1] += scratch;
            auto *keys = arena.allocate<instances::Key>(h.items);
            instances::discover({input}, keys, &error);
            if (error != ~0ull)
                fail("invalid instance graph");
            blocks(h.items, [&] {
                instances::specialize(input, h.words, h.items, keys, &error);
            });
            if (error != ~0ull)
                fail("invalid specialization");
            blocks(h.items, [&] { instances::check_typed(input, &error); });
            if (error != ~0ull)
                fail("invalid typed template");
            return;
        }
        if (h.magic == WideMir || h.magic == Typed) {
            input = words.data();
            capacity =
                h.magic == WideMir ? wide::validate({input}) : validate({input}, words.size());
            ops = h.ops;
            return;
        }
        executable = h.magic == program_native::Magic;
        if (h.magic != source::SourceMagic && !executable && h.ops != 32)
            fail("source namespace");
        if (h.magic == bundle::Magic)
            bundle_input(words.data(), h, nonce);
        else if (h.magic == source::SourceMagic || h.magic == source::LibraryMagic ||
                 h.magic == types::Magic || executable)
            source_input(words.data(), h);
        else
            fail("unsupported flat compiler input");
    }

    Object *diagnostic() {
        auto *reply = arena.allocate<U>(sizeof(Object) / sizeof(U));
        U fields[] = {16, 0, hir::Diagnostic, U(error) & 255, U(error) >> 8, U(error >> 32)};
        memcpy(reply, fields, sizeof(fields));
        return reinterpret_cast<Object *>(reply);
    }

    Object *run(U flags, bool resident) {
        U policy = (flags & ipc::PassBits) >> ipc::PassShift;
        bool observe = policy || (flags & ipc::Probe);
        if (observe && flags & (ipc::NoOpt | ipc::Stack))
            fail("SSA requires optimization and register allocation");
        if (error != ~0ull)
            return diagnostic();
        if (resident)
            capacity = min(capacity, size_t(ipc::Limit));
        auto *obj = reinterpret_cast<Object *>(arena.allocate<unsigned char>(capacity));
        memset(obj, 0, sizeof(Object));
        Image x{input, &error, &obj->fragment_overflow, policy, observe ? &stats : nullptr};
        bool wide = x.h().magic == WideMir;
        U n = x.h().items;
#ifdef GPU_GRAPH_CODEGEN
        if (wide && (policy & ssa::Calls)) {
            U *expanded = arena.allocate<U>(expand::words(x.h()));
            ops = expand::fragments(x.h());
            memcpy(expanded,input,4ull*x.h().words);
            blocks(n,[&] { expand::inlineGraph(x,expanded,x.stats); });
            x.p = input = expanded;
        }
#endif
        if (!(flags & ipc::NoOpt))
            blocks(n, [&] {
                if (wide)
                    wide::simplify(x, input, &counts);
                else
                    typed::optimize(x, input, &counts);
            });
        Ins *table = nullptr;
        if (!wide && (policy & ssa::Calls)) {
            table = arena.allocate<Ins>(n);
            blocks(n, [&] { ssa::summaries(x, table); });
        }
        if (table || (policy & (ssa::Loops | ssa::Scalars | ssa::Schedule)))
            blocks(n, [&] { ssa::transform(x, input, table); });
        bool registers = !(flags & ipc::Stack);
        auto *live = !wide && registers ? arena.allocate<alloc::Block>(ops) : nullptr;
        auto *pieces = arena.allocate<SectionPiece>(n);
        auto *code = arena.allocate<MemoryFragment>(ops);
        blocks(n, [&] {
            if (wide)
                wide::lower_wide(x, code, pieces, registers);
            else
                lower_memory(x, code, pieces, live);
        });
        if (obj->fragment_overflow)
            fail("native fragment capacity");
        if (executable)
            program_native::plan_executable(x, pieces, obj, capacity, &entry);
        else
            plan(x, pieces, obj, capacity);
        if (!obj->size || obj->size > capacity - 8)
            fail("object capacity");
        if (executable) {
            blocks(n, [&] { program_native::link_executable(x, pieces, code, obj, &error); });
            if (error != ~0ull)
                return diagnostic();
        } else
            blocks(n, [&] { write_object(x, pieces, code, obj); });
        if (counts.rejected)
            fail("unproven reachable assertion");
        return obj;
    }

    void report(U flags, Wide nonce, Wide request) const {
        U policy = (flags & ipc::PassBits) >> ipc::PassShift;
        if (policy || (flags & ipc::Probe)) {
            auto &s = stats;
            fprintf(stderr,
                    "CPU ssa mask=%u inlined=%u promoted=%u propagated=%u erased=%u "
                    "threaded=%u reduced=%u fallthrough=%u reordered=%u direct=%u spills=%u "
                    "frames=%u largest=%u nonce=%llu request=%016llx\n",
                    policy, s.inlined, s.promoted, s.propagated, s.erased, s.threaded, s.reduced,
                    s.fallthrough, s.reordered, s.direct, s.spills, s.frame, s.largest,
                    (unsigned long long)nonce, (unsigned long long)request);
        }
    }
};

#ifdef GPU_COMPILER_PIE
#include "../program-linked/fused.hpp"
#endif
Result compile(Arena &arena, std::vector<U> &words, U flags, Wide nonce = 0) {
    auto begin = ipc::now();
    arena.cursor = 0;
    Wide request = digest(words.data(), words.size() * sizeof(U));
#ifdef GPU_COMPILER_PIE
    linked::Job job(words);
#endif
    if (words[0] == constants::Magic) {
        Header h;
        memcpy(&h, words.data(), sizeof(h));
        source::Limits limits(h);
        if (h.ops != 32 || h.words != words.size())
            fail("constant namespace");
        auto *tokens = arena.allocate<source::Token>(limits.bytes);
        auto *reply = arena.allocate<U>(sizeof(Object) / 4);
        blocks(limits.bytes, [&] {
            source::lex_lines(reinterpret_cast<const char *>(words.data() + 14), limits.bytes,
                              tokens);
        });
        constants::export_literal(words.data(), tokens, reply);
#ifdef GPU_GRAPH_XID
        if (reply[0] == 56) graph_store::keep(2, nullptr, reply+2, reply[0]);
#endif
        return {reinterpret_cast<Object *>(reply), request, digest(reply + 2, reply[0])};
    }
#ifdef GPU_GRAPH_XID
    bool bundled = words[0] == bundle::Magic;
#endif
    Compiler c{arena};
    c.ingest(words, nonce);
    auto frontend = ipc::now();
    auto *obj = c.run(flags, arena.resident);
#ifdef GPU_GRAPH_XID
    if (bundled && obj->size != 16)
        graph_store::keep(1, &obj->header, &obj->header, obj->size);
#endif
#ifdef GPU_COMPILER_PIE
    if (job.enabled()) obj = linked::finish(arena, job, obj);
#endif
    auto end = ipc::now();
    c.report(flags, nonce, request);
    fprintf(stderr, "CPU flat request=%016llx frontend_us=%lld backend_us=%lld used=%zu\n",
            (unsigned long long)request, (long long)(frontend - begin), (long long)(end - frontend),
            arena.cursor);
    return {obj, request, digest(&obj->header, obj->size)};
}
#include "../whole-batch/entry.hpp"
