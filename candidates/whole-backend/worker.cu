#include "object.hpp"
#include "../whole-memory/select.hpp"
#include "../typed-mir/optimize.hpp"
#include <cuda_runtime.h>
#include "../whole-source/parse.hpp"
#include "../whole-instances/specialize.hpp"
#include "../whole-lexer/compile.hpp"

#define CUDA(expr)                                                                                 \
    do {                                                                                           \
        cudaError_t status = (expr);                                                               \
        if (status != cudaSuccess)                                                                 \
            fail(cudaGetErrorString(status));                                                      \
    } while (0)
template <class T> T *device(size_t count) {
    T *p = nullptr;
    CUDA(cudaMalloc(&p, count * sizeof(T)));
    return p;
}
// Final publication only. The output size stays on device until the ELF is complete.
// On GB10 these mapped host pages support direct coalesced writes.
__global__ void publish(const Object *obj, unsigned char *dest, const Counts *counts,
                        size_t capacity, const hir::Status *error, const U *num_ops, U num_sizes) {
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
int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--version")) {
        puts(WHOLE_VERSION);
        return 0;
    }
    if (argc != 1)
        fail("expected no arguments");
    Header h;
    if (fread(&h, sizeof(h), 1, stdin) != 1 || h.words < 6 || h.words > 16 * 1024 * 1024)
        fail("invalid request size");
    std::vector<U> words(h.words);
    memcpy(words.data(), &h, sizeof(h));
    if (fread(words.data() + 6, 4, h.words - 6, stdin) != h.words - 6 || fgetc(stdin) != EOF ||
        ferror(stdin))
        fail("framing");
    size_t bytes = words.size() * 4;
    bool source_mode = h.magic == source::SourceMagic;
    bool from_hir = h.magic == hir::Magic || source_mode;
    source::Limits limits;
    source::Token *tokens = nullptr;
    source::Entry *entries = nullptr;
    source::Context *contexts = nullptr;
    if (source_mode) {
        limits = source::Limits(h);
        h = {hir::Magic, limits.tree_words, limits.items, limits.nodes, 0, 0};
        tokens = device<source::Token>(limits.bytes);
        entries = device<source::Entry>(h.items);
        contexts = device<source::Context>(h.items * source::Depth);
    }
    bool instantiate = h.magic == instances::Magic;
    const Wide request = digest(words.data(), bytes);
    instances::Key *keys = nullptr;
    U scratch = 0;
    bool wide_mir = h.magic == WideMir;
    size_t capacity = source_mode ? limits.output : wide_mir ? wide::validate({words.data()}) :
                      instantiate ? instances::validate({words.data()}, scratch) :
                      from_hir ? hir::validate({words.data()}) : validate({words.data()}, words.size());
    auto *input = device<U>(from_hir ? hir::words(h) : h.words + scratch);
    U *upload = from_hir ? input + hir::prefix(h.items) : input;
    U *raw = source_mode ? device<U>(words.size()) : upload;
    U num_sizes = source_mode ? 3 : 1;
    hir::Status *error = nullptr;
    hir::Frame *frames = nullptr;
    U *num_ops = nullptr;
    U nodes = h.ops;
    if (from_hir) {
        error = device<hir::Status>(1);
        frames = device<hir::Frame>(nodes);
        num_ops = device<U>(num_sizes);
        CUDA(cudaMemset(error, 255, sizeof(*error)));
        CUDA(cudaMemset(num_ops, 0, num_sizes * sizeof(U)));
        h.ops = hir::capacity(nodes, h.items);
        h.magic = Typed;
        h.cgus = 1;
    }
    if (instantiate) {
        keys = device<instances::Key>(h.items);
        error = device<hir::Status>(1);
        CUDA(cudaMemset(error, 255, sizeof(*error)));
        // Reserve disjoint device-only outputs beyond the uploaded template region.
        h.magic = words[0] = Typed;
        words[1] += scratch;
    }
    Image image{input, error};
    bool regalloc = !getenv("GPU_STACK_ONLY");
    auto *live = regalloc && !wide_mir ? device<alloc::Block>(h.ops) : nullptr;
    auto *pieces = device<SectionPiece>(h.items);
    bool memory = memory_mode(h.magic), typed = h.magic == Typed || wide_mir;
    auto *code =
        device<unsigned char>(h.ops * (memory ? sizeof(MemoryFragment) : sizeof(Fragment)));
    auto *output = reinterpret_cast<Object *>(device<unsigned char>(capacity));
    unsigned char *reply = nullptr, *mapped = nullptr;
    bool early = h.magic == Early || typed;
    U plan_threads = getenv("GPU_SERIAL_PLAN") ? 1 : LayoutThreads;
    Counts *counts = early ? device<Counts>(1) : nullptr;
    Flow *space = h.magic == Early ? device<Flow>(h.ops) : nullptr;
    size_t counters = early ? sizeof(Counts) : 0;
    if (early)
        CUDA(cudaMemset(counts, 0, counters));
    if (from_hir) counters += num_sizes * sizeof(U);
    CUDA(cudaHostAlloc(&reply, capacity + counters, cudaHostAllocMapped));
    CUDA(cudaHostGetDevicePointer(&mapped, reply, 0));
    cudaEvent_t ev[7];
    for (auto &e : ev)
        CUDA(cudaEventCreate(&e));
    CUDA(cudaMemset(output, 0, capacity));
    if (source_mode) {
        CUDA(cudaMemset(upload, 0, sizeof(Header)));
        CUDA(cudaMemset(tokens, 0, limits.bytes * sizeof(source::Token)));
    }
    CUDA(cudaEventRecord(ev[0]));
    CUDA(cudaMemcpy(raw, words.data(), bytes, cudaMemcpyHostToDevice));
    CUDA(cudaEventRecord(ev[1]));
    if (instantiate) {
        instances::discover<<<1, 128>>>(image, keys, error);
        CUDA(cudaGetLastError());
        instances::specialize<<<h.items, 128>>>(input, h.words, h.items, keys, error);
        CUDA(cudaGetLastError());
        instances::check_typed<<<(h.items+63)/64, 64>>>(input, error);
        CUDA(cudaGetLastError());
    }
    if (source_mode) {
        auto *text = reinterpret_cast<const char *>(raw + 6) + words[3];
        source::lex_lines<<<(limits.bytes + 255) / 256, 256>>>(text, limits.bytes, tokens);
        CUDA(cudaGetLastError());
        source::catalog<<<1, source::Threads>>>(raw, tokens, entries, upload, limits, error);
        CUDA(cudaGetLastError());
        source::parse_bodies<<<(h.items + 63) / 64, 64>>>(raw, tokens, entries, upload, contexts, limits, error);
        CUDA(cudaGetLastError());
        source::seal<<<1, 1>>>(upload, limits, error, num_ops);
        CUDA(cudaGetLastError());
    }
    cudaEvent_t lowered;
    if (from_hir) {
        CUDA(cudaEventCreate(&lowered));
        hir::compile<<<(h.items + 63) / 64, 64>>>({upload}, input, frames, error, num_ops,
                                                    source_mode ? hir::prefix(h.items) : 0);
        CUDA(cudaGetLastError());
        CUDA(cudaEventRecord(lowered));
    }
    if (wide_mir && !getenv("GPU_TYPED_NO_OPT")) {
        wide::simplify<<<h.items, 128>>>(image, input, counts);
        CUDA(cudaGetLastError());
    } else if (typed && !getenv("GPU_TYPED_NO_OPT")) {
        typed::optimize<<<h.items, 128>>>(image, input, counts);
        CUDA(cudaGetLastError());
    } else if (h.magic == Early) {
        optimize<<<h.items, 128>>>(input, space, counts);
        CUDA(cudaGetLastError());
    }
    CUDA(cudaEventRecord(ev[2]));
    if (wide_mir)
        wide::lower_wide<<<h.items, 128>>>(image, reinterpret_cast<MemoryFragment *>(code), pieces, regalloc);
    else if (memory)
        lower_memory<<<h.items, 128>>>(image, reinterpret_cast<MemoryFragment *>(code), pieces, live);
    else
        lower<<<h.items, 128>>>(image, reinterpret_cast<Fragment *>(code), pieces, live);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[3]));
    plan<<<1, plan_threads>>>(image, pieces, output);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[4]));
    if (memory)
        write_object<<<h.items, 128>>>(image, pieces, reinterpret_cast<MemoryFragment *>(code),
                                       output);
    else
        write_object<<<h.items, 128>>>(image, pieces, reinterpret_cast<Fragment *>(code), output);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[5]));
    publish<<<min(h.ops, 1024u), 256>>>(output, mapped, counts, capacity, error, num_ops, num_sizes);
    CUDA(cudaGetLastError());
    CUDA(cudaEventRecord(ev[6]));
    CUDA(cudaEventSynchronize(ev[6]));
    float ms[6];
    for (int i = 0; i < 6; i++)
        CUDA(cudaEventElapsedTime(&ms[i], ev[i], ev[i + 1]));
    if (from_hir) {
        float check_ms;
        CUDA(cudaEventElapsedTime(&check_ms, ev[1], lowered));
        CUDA(cudaEventDestroy(lowered));
        U reserved = h.ops;
        memcpy(&h.ops, reply + capacity + sizeof(Counts), sizeof(U));
        if (source_mode) {
            U *sizes = reinterpret_cast<U *>(reply + capacity + sizeof(Counts));
            nodes = sizes[2];
            fprintf(stderr, "GPU source active=%u bytes=%u slots=%u\n", sizes[1], limits.bytes, h.items);
            CUDA(cudaFree(raw));
            CUDA(cudaFree(tokens));
            CUDA(cudaFree(entries));
            CUDA(cudaFree(contexts));
        }
        fprintf(stderr, "GPU HIR nodes=%u functions=%u grid=%u lanes=64 mir_ops=%u "
                "reserved_ops=%u check_lower_ms=%.6f\n",
                nodes, h.items, (h.items + 63) / 64, h.ops, reserved, check_ms);
        CUDA(cudaFree(error));
        CUDA(cudaFree(frames));
        CUDA(cudaFree(num_ops));
    }
    for (auto &e : ev)
        CUDA(cudaEventDestroy(e));
    if (early) {
        if (space)
            CUDA(cudaFree(space));
        CUDA(cudaFree(counts));
    }
    if (live)
        CUDA(cudaFree(live));
    CUDA(cudaFree(input));
    CUDA(cudaFree(code));
    CUDA(cudaFree(pieces));
    CUDA(cudaFree(output));
    const auto *obj = reinterpret_cast<const Object *>(reply);
    if (instantiate) {
        CUDA(cudaFree(keys));
        CUDA(cudaFree(error));
        if (obj->size == 16) {
            U *diagnostic = reinterpret_cast<U *>(reply + 8);
            fprintf(stderr, "instance specialization rejected symbol=%u code=%u\n",
                    diagnostic[3], diagnostic[1]);
            fail("invalid instance graph or typed template");
        }
        fprintf(stderr, "GPU specialized grid=%u lanes=128 scratch_words=%u\n", h.items, scratch);
    }
    if (!obj->size || obj->size > capacity - 8)
        fail("object capacity");
    Counts stats{};
    if (early) {
        memcpy(&stats, reply + capacity, sizeof(stats));
        if (stats.rejected)
            fail("unproven reachable assertion");
    }
    Wide receipt[] = {request, digest(&obj->header, obj->size)};
    fprintf(stderr,
            "GPU whole cgus=%u items=%u ops=%u grid=%u threads=128 upload=%zu reserved=%zu "
            "readback=%zu elf=%u plan_threads=%u folded=%u copies=%u branches=%u proved=%u "
            "dead=%u unreachable=%u fallthrough=%u locals=%u packed=%u blocks=%u "
            "removed_blocks=%u reductions=%u regalloc=%u times_ms=%.6f,%.6f,%.6f,%.6f,%.6f,%.6f\n",
            h.cgus, h.items, h.ops, h.items, bytes, capacity, obj->size + 8 + counters, obj->size,
            plan_threads, stats.folded, stats.copies, stats.branches, stats.proved, stats.dead,
            stats.unreachable, stats.fallthrough, stats.locals, stats.packed, stats.blocks,
            typed ? 0u : stats.removed_blocks, typed ? stats.reductions : 0u, unsigned(regalloc), ms[0], ms[1], ms[2], ms[3], ms[4], ms[5]);
    if (fwrite(&obj->header, 1, obj->size, stdout) != obj->size ||
        fwrite(receipt, sizeof(receipt), 1, stdout) != 1 || fflush(stdout))
        fail("output failed");
    CUDA(cudaFreeHost(reply));
}
