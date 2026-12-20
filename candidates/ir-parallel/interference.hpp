#pragma once
#include "../resident-mir/object.hpp"

// Uniform per service. The optional pre-pruning snapshot is only allocated
// by the single-request verification probe.
struct UnitSchedule {
    bool warp = false;
    bool parallel = false;
    Facts *facts = nullptr;
};

// One warp owns the whole interference matrix, one local per lane. The
// fixed-point transfer already accounted for elimination of unused work.
template<U N>
DEVICE inline void finish_warp(Program p, Arena &a, U id, const Def &d,
                               BodyStorage<N> &b, Code code, Optimizer &opt,
                               U passes, UnitSchedule schedule, U *rows) {
    constexpr U full = 0xffffffffu;
    U lane = threadIdx.x % 32;
    U folds = 0, dead = 0;
    if (schedule.parallel) {
        U row = 0;
        if (lane < d.locals) {
            for (U pc = 0; pc < d.count; ++pc) {
                U mask = b.live[pc];
                if (mask & bit(lane)) row |= mask;
            }
            rows[lane] = row;
        }
        // Each lane rewrites only its own instructions. live_out reads
        // immutable liveness masks. All lanes vote, including the tail.
        for (U start = 0; start < d.count; start += 32) {
            U pc = start + lane;
            bool fold = false, kill = false;
            if (pc < d.count) {
                auto &s = b.ins[pc];
                fold = (s.op == Copy || s.op == Jump) && s.subst;
                kill = s.op <= Ne && !(live_out(s, pc, b.live) & bit(s.dst));
                if (kill) s.op = Dead;
            }
            folds += __popc(__ballot_sync(full, fold));
            dead += __popc(__ballot_sync(full, kill));
        }
        __syncwarp();
    }
    if (!lane) {
        b.passes = passes;
        b.folded = folds;
        b.eliminated = dead;
        b.colors = 0;
        finish_body(p, a, id, d, b, code, opt, schedule.parallel ? rows : nullptr, schedule.facts);
    }
}
