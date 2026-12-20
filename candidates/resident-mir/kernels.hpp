#pragma once
// The y dimension selects the crate. Single requests always use slot zero.
#include "object.hpp"

__global__ void discover(Program p, Arena *a) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    specialize(p, a->graph);
}

__global__ void compile_instances(Program p, Arena *a) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    U id = blockIdx.x, pc = threadIdx.x;
    if (id >= a->graph.count) return;
    auto key = a->graph.keys[id];
    const Def &d = p.def(key.def);
    Body &b = a->bodies[id];
    if (pc < d.locals) b.types[pc] = subst(p.words[d.types + pc], key);
    if (pc < d.count) prepare(p, a->graph, id, b, pc);

    // Monotone dataflow from empty live sets. Read one generation and
    // publish the next together, including back edges and call continuations.
    __shared__ U live[MaxOps];
    live[pc] = 0;
    __syncthreads();
    U passes = 0;
    for (;;) {
        U next = 0;
        if (pc < d.count) {
            const auto &s = b.ins[pc];
            next = transfer(s, live_out(s, pc, live));
        }
        bool changed = next != live[pc];
        __syncthreads();
        live[pc] = next;
        ++passes;
        if (!__syncthreads_or(changed)) break;
    }
    b.live[pc] = live[pc];
    __syncthreads();
    if (pc == 0) {
        b.passes = passes;
        allocate(d, b);
        if (!select(d, b, a->code[id])) a->errors[id] = 1;
    }
}

__global__ void emit_elf(Program p, Arena *a) {
    a += blockIdx.y;
    p.words += blockIdx.y * MaxWords;
    object(p, *a);
}
