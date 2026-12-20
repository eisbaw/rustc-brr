#pragma once
#include <cstdlib>
#include "../ir-parallel/interference.hpp"

// Two independent warps per CTA, each owning both halves of a compact body.
constexpr U WarpOps = 64, WarpsPerBlock = 2;
static_assert(MaxLocals <= 32 && WarpOps == 2 * 32);

inline bool unit_schedule(UnitSchedule &schedule) {
    const char *name = std::getenv("GPU_UNIT_SCHEDULE");
    if (!name || !strcmp(name, "block")) schedule.warp = false;
    else if (!strcmp(name, "warp")) schedule.warp = true;
    else {
        fprintf(stderr, "GPU_UNIT_SCHEDULE must be block or warp\n");
        return false;
    }
    if (name) fprintf(stderr, "GPU unit=%s\n", name);
    const char *ir = std::getenv("GPU_IR_SCHEDULE");
    if (!ir || !strcmp(ir, "serial")) schedule.parallel = false;
    else if (!strcmp(ir, "lanes")) schedule.parallel = true;
    else {
        fprintf(stderr, "GPU_IR_SCHEDULE must be serial or lanes\n");
        return false;
    }
    if (ir) fprintf(stderr, "GPU ir=%s\n", ir);
    return true;
}

__global__ void compile_warps(Program p, Arena *a, U *scratch, Capacity cap, UnitSchedule schedule) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    const U warp = threadIdx.x / 32, lane = threadIdx.x % 32;
    const U id = blockIdx.x * WarpsPerBlock + warp;
    if (id >= a->graph.count) return;
    auto key = a->graph.keys[id];
    const Def &d = p.def(key.def);
    if (d.count > WarpOps) return;

    __shared__ BodyStorage<WarpOps> bodies[WarpsPerBlock];
    __shared__ Optimizer opt[WarpsPerBlock];
    auto &b = bodies[warp];
    if (lane < d.locals) b.types[lane] = subst(p.words[d.types + lane], key);
    for (U pc = lane; pc < WarpOps; pc += 32) {
        if (pc < d.count) prepare(p, a->graph, id, b, pc);
        b.live[pc] = 0;
    }
    __syncwarp();

    // All lanes participate. Finish reading both halves of the old
    // generation before publishing any writes, even for cross-half edges.
    U passes = 0;
    for (;;) {
        U next[2] = {};
        bool changed = false;
        #pragma unroll
        for (U part = 0; part < 2; ++part) {
            U pc = lane + part * 32;
            if (pc < d.count) {
                const auto &s = b.ins[pc];
                next[part] = transfer(s, live_out(s, pc, b.live));
                changed |= next[part] != b.live[pc];
            }
        }
        __syncwarp();
        b.live[lane] = next[0];
        b.live[lane + 32] = next[1];
        __syncwarp();
        ++passes;
        if (!__any_sync(0xffffffffu, changed)) break;
    }
    __shared__ U rows[WarpsPerBlock][MaxLocals];
    finish_warp(p, *a, id, d, b, Code(scratch, cap, blockIdx.y * cap.instances + id),
                opt[warp], passes, schedule, rows[warp]);
}
