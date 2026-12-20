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
static void compile(Program p, Arena &a, U workers, U *scratch, Capacity cap, Facts *facts) {
    specialize(p, a.graph);
    // A worker owns an entire instance. No shared mutable allocator, and
    // the implicit OpenMP barrier publishes all fixups before ELF layout.
    #pragma omp parallel for schedule(static) num_threads(workers) if(workers > 1)
    for (U id = 0; id < a.graph.count; ++id) {
        Key key = a.graph.keys[id];
        const auto &d = p.def(key.def);
        Body b;
        b.folded = b.eliminated = b.passes = b.colors = 0;
        memset(b.live, 0, d.count * sizeof(U));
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
        Optimizer opt;
        finish_body(p, a, id, d, b, Code(scratch, cap, id), opt, nullptr, facts);
    }
    prune(p, a);
    layout(p, a, prefix(a));
    #pragma omp parallel for schedule(static) num_threads(workers) if(workers > 1)
    for (U id = 0; id < a.graph.count; ++id)
        scatter(p, a, Code(scratch, cap, id), id);
}
#else
#define CUDA(call) do { cudaError_t e = (call); if (e != cudaSuccess) { \
    fprintf(stderr, "%s: %s\n", #call, cudaGetErrorString(e)); return 1; } } while (0)
#endif

int main(int argc, char **argv) {
    bool replay = argc == 2 && !strcmp(argv[1], "--replay");
#ifdef __CUDACC__
    bool units = argc == 2 && !strcmp(argv[1], "--unit-profile");
    replay |= units;
#endif
    bool observe = argc == 2 && !strcmp(argv[1], "--ir-facts");
    if (argc != 1 && !replay && !observe) {
        fprintf(stderr, "expected no arguments, --ir-facts or --replay\n");
        return 1;
    }
    std::vector<U> words;
    if (!read_request(words)) {
        fprintf(stderr, "invalid GPU5 input\n");
        return 1;
    }
    Capacity cap;
    cap.include(words.data());
    std::vector<Facts> facts(observe ? cap.instances : 0);
#ifdef __CUDACC__
    size_t size = words.size() * sizeof(U);
    UnitSchedule schedule;
    if (!unit_schedule(schedule)) return 1;
    if (observe) {
        CUDA(cudaMalloc(&schedule.facts, facts.size() * sizeof(Facts)));
        CUDA(cudaMemset(schedule.facts, 0, facts.size() * sizeof(Facts)));
    }
    U *input;
    Arena *arena;
    U *scratch;
    CUDA(cudaMalloc(&scratch, cap.bytes()));
    CUDA(cudaMalloc(&input, size));
    CUDA(cudaMalloc(&arena, sizeof(Arena)));
    CUDA(cudaMemcpy(input, words.data(), size, cudaMemcpyHostToDevice));
    cudaEvent_t start, finish;
    CUDA(cudaEventCreate(&start));
    CUDA(cudaEventCreate(&finish));
    if (units) {
        discover<<<1, ScanWidth>>>({input}, arena);
        CUDA(cudaGetLastError());
        Graph graph;
        CUDA(cudaMemcpy(&graph, &arena->graph, sizeof(Graph), cudaMemcpyDeviceToHost));
        auto defs = reinterpret_cast<const Def *>(words.data() + HeaderWords);
        U counts[MaxOps + 1] = {};
        for (U id = 0; id < graph.count; ++id) ++counts[defs[graph.keys[id].def].count];
        for (U ops = 1; ops <= MaxOps; ++ops)
            if (counts[ops]) fprintf(stderr, "ops=%u count=%u\n", ops, counts[ops]);
        fprintf(stderr, "capacity=%u stride_ops=%u scratch=%zu\n", cap.instances, cap.ops, cap.bytes());
        auto report = [](const char *name, auto kernel, U threads, U blocks) {
            cudaFuncAttributes attr;
            int resident;
            CUDA(cudaFuncGetAttributes(&attr, kernel));
            CUDA(cudaOccupancyMaxActiveBlocksPerMultiprocessor(&resident, kernel, threads, 0));
            fprintf(stderr, "kernel=%s threads=%u blocks=%u active_blocks_per_sm=%d shared=%zu regs=%d\n",
                    name, threads, blocks, resident, attr.sharedSizeBytes, attr.numRegs);
            return 0;
        };
        bool warp = schedule.warp;
        if (warp && report("warp", compile_warps, 32 * WarpsPerBlock,
                           (cap.instances + WarpsPerBlock - 1) / WarpsPerBlock)) return 1;
        if ((!warp || cap.ops > WarpOps) && report("block", compile_instances, MaxOps, cap.instances))
            return 1;
    }
    std::unique_ptr<Result> storage(new Result);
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
    std::unique_ptr<Arena> arena(new Arena);
    std::unique_ptr<U[]> scratch(new U[cap.bytes()/sizeof(U)]);
    auto &out = arena->out;
#endif
    std::vector<unsigned char> expected;
    for (int i = 0; i < (replay ? 32 : 1); ++i) {
#ifdef __CUDACC__
        // Layout can prune helpers. Recreate the graph outside the measured interval.
        if (units) discover<<<1, ScanWidth>>>({input}, arena);
        CUDA(cudaEventRecord(start));
        if (units) {
            launch_instances({input}, arena, scratch, cap, schedule, 1);
            CUDA(cudaGetLastError());
        } else {
            CUDA(launch_pipeline({input}, arena, scratch, cap, schedule));
        }
        CUDA(cudaEventRecord(finish));
        CUDA(cudaEventSynchronize(finish));
        float ms;
        CUDA(cudaEventElapsedTime(&ms, start, finish));
        double micros = ms * 1000;
        if (units) {
            plan_elf<<<1, ScanWidth>>>({input}, arena);
            write_elf<<<(cap.instances + 127) / 128,128>>>({input}, arena, scratch, cap);
            CUDA(cudaGetLastError());
        }
        CUDA(download(&out, arena));
#else
        using Clock = std::chrono::steady_clock;
        auto start = Clock::now();
        compile({words.data()}, *arena, workers, scratch.get(), cap, observe ? facts.data() : nullptr);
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
    if (observe) {
        CUDA(cudaMemcpy(facts.data(), schedule.facts, facts.size() * sizeof(Facts), cudaMemcpyDeviceToHost));
        CUDA(cudaFree(schedule.facts));
    }
    CUDA(cudaEventDestroy(start));
    CUDA(cudaEventDestroy(finish));
    CUDA(cudaFree(input));
    CUDA(cudaFree(scratch));
    CUDA(cudaFree(arena));
#endif
    for (U id = 0; id < facts.size(); ++id) {
        auto &f = facts[id];
        if (!f.count) continue;
        if (f.count > MaxOps || f.locals > MaxLocals) return 1;
        fprintf(stderr, "facts %u %u %u %u %u %u %u %u %u %u", id, f.key.def, f.key.type,
                f.parallel, f.passes, f.count, f.locals, f.folds, f.dead, f.colors);
        for (U i = 0; i < f.count; ++i) fprintf(stderr, " %u %u", f.live[i], f.op[i]);
        for (U i = 0; i < f.locals; ++i) fprintf(stderr, " %u %u", f.conflicts[i], f.color[i]);
        fputc('\n', stderr);
    }
    return fwrite(out.bytes, 1, out.size, stdout) != out.size || fflush(stdout);
}
