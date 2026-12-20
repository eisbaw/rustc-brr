// Same packed MIR and ELF contract as resident-mir. The CUDA build is only
// for measuring device execution from the exact same captured input.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <vector>
#ifdef __CUDACC__
#include <cuda_runtime.h>
#include "../resident-mir/kernels.hpp"
#else
#include <omp.h>
#include "../resident-mir/object.hpp"
#endif

#ifndef __CUDACC__
static void compile(Program p, Arena &a, U workers) {
    specialize(p, a.graph);
    // A worker owns an entire instance. No shared mutable allocator, and
    // the implicit OpenMP barrier publishes all fixups before ELF layout.
    #pragma omp parallel for schedule(static) num_threads(workers) if(workers > 1)
    for (U id = 0; id < a.graph.count; ++id) {
        Key key = a.graph.keys[id];
        const auto &d = p.def(key.def);
        auto &b = a.bodies[id];
        for (U l = 0; l < d.locals; ++l) b.types[l] = subst(p.words[d.types + l], key);
        for (U pc = 0; pc < d.count; ++pc) prepare(p, a.graph, id, b, pc);
        // A reverse scan can use newly computed successors immediately.
        // Repeat until back edges also reach a fixed point.
        bool changed;
        do {
            changed = false;
            for (U pc = d.count; pc-- > 0;) {
                const auto &s = b.ins[pc];
                U in = transfer(s, live_out(s, pc, b.live));
                changed |= in != b.live[pc];
                b.live[pc] = in;
            }
            ++b.passes;
        } while (changed);
        allocate(d, b);
        if (!select(d, b, a.code[id])) a.errors[id] = 1;
    }
    object(p, a);
}
#else
#define CUDA(call) do { cudaError_t e = (call); if (e != cudaSuccess) { \
    fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(e)); return 1; } } while (0)
#endif

int main(int argc, char **argv) {
    bool replay = argc == 2 && !strcmp(argv[1], "--replay");
    if (argc != 1 && !replay) {
        fprintf(stderr, "expected no arguments or --replay\n");
        return 1;
    }
    std::vector<U> words(MaxWords);
    size_t size = fread(words.data(), 1, words.size() * sizeof(U), stdin);
    if (size % sizeof(U) || fgetc(stdin) != EOF || ferror(stdin)
        || !valid(words.data(), size / sizeof(U))) {
        fprintf(stderr, "invalid GPU1 input\n");
        return 1;
    }
#ifdef __CUDACC__
    U *input;
    Arena *arena;
    CUDA(cudaMalloc(&input, size));
    CUDA(cudaMalloc(&arena, sizeof(Arena)));
    CUDA(cudaMemcpy(input, words.data(), size, cudaMemcpyHostToDevice));
    cudaEvent_t start, finish;
    CUDA(cudaEventCreate(&start));
    CUDA(cudaEventCreate(&finish));
    auto storage = std::make_unique<Result>();
    auto &out = *storage;
#else
    const char *count = getenv("FLAT_THREADS");
    char *end = nullptr;
    long workers = strtol(count ? count : "1", &end, 10);
    if (*end || workers < 1 || workers > 16) {
        fprintf(stderr, "FLAT_THREADS must be 1..16\n");
        return 1;
    }
    omp_set_dynamic(0);
    auto arena = std::make_unique<Arena>();
    auto &out = arena->out;
#endif
    std::vector<unsigned char> expected;
    for (int i = 0; i < (replay ? 32 : 1); ++i) {
#ifdef __CUDACC__
        CUDA(cudaMemset(arena, 0, sizeof(Arena)));
        CUDA(cudaEventRecord(start));
        discover<<<1,1>>>({input}, arena);
        compile_instances<<<MaxInstances,MaxOps>>>({input}, arena);
        emit_elf<<<1,1>>>({input}, arena);
        CUDA(cudaGetLastError());
        CUDA(cudaEventRecord(finish));
        CUDA(cudaEventSynchronize(finish));
        float ms;
        CUDA(cudaEventElapsedTime(&ms, start, finish));
        double micros = ms * 1000;
        CUDA(cudaMemcpy(&out, &arena->out, sizeof(out), cudaMemcpyDeviceToHost));
#else
        using Clock = std::chrono::steady_clock;
        if (i) memset(arena.get(), 0, sizeof(Arena));
        auto start = Clock::now();
        compile({words.data()}, *arena, workers);
        double micros = std::chrono::duration<double, std::micro>(Clock::now()-start).count();
#endif
        if (out.error || !out.size || out.size > ObjectLimit) {
            fprintf(stderr, "invalid output, code %u, bytes %u\n", out.error, out.size);
            return 1;
        }
        if (!i) expected.assign(out.bytes, out.bytes + out.size);
        if (out.size != expected.size() || memcmp(out.bytes, expected.data(), out.size)) {
            fprintf(stderr, "nondeterministic output at iteration %d\n", i);
            return 1;
        }
        fprintf(stderr, "instances=%u execute_us=%.3f\n", out.instances, micros);
    }
#ifdef __CUDACC__
    CUDA(cudaEventDestroy(start));
    CUDA(cudaEventDestroy(finish));
    CUDA(cudaFree(input));
    CUDA(cudaFree(arena));
#endif
    return fwrite(out.bytes, 1, out.size, stdout) != out.size || fflush(stdout);
}
