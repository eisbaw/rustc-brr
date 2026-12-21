#pragma once
#include "../resident-opt/optimizer.hpp"

// Single-definition propagation over a whole function. The key invariant
// is Rust's definite initialization: every defined read of an unaliased
// uniform local sees its unique initializer, even around a loop backedge.
// Multiple defs, partial stores, arguments, address escapes and call results
// are overdefined. Dereferences are never forwarded or deleted.
namespace typed {
constexpr U Unknown = ~0u;
struct Facts {
    U def[1024], known[1024];
    Wide value[1024];

    __device__ bool direct(Image x, const Item &f, const Arg &a) const {
        return a.tag == 8 && !a.b && !a.c && bytes(a) && bytes(a) <= 8 &&
               bytes(a) == size_of(local_type(x, f, a.a));
    }
    __device__ void define(Image x, const Item &f, const Ins &s, U pc) {
        const Arg &dst = s.args[2];
        if (s.op == Address && s.args[0].tag == 8)
            atomicExch(&def[s.args[0].a], Unknown);
        if (s.op == Call)
            atomicExch(&def[s.dst], Unknown);
        if ((s.op < Return || (s.op >= Aggregate && s.op <= Metadata)) && dst.tag == 8) {
            if (!direct(x, f, dst) || atomicCAS(&def[dst.a], 0u, pc + 1))
                atomicExch(&def[dst.a], Unknown);
        }
    }
    __device__ bool publish(const Item &f, const Ins *ops) {
        bool changed = false;
        for (U i = threadIdx.x; i < f.locals; i += blockDim.x) {
            if (!def[i] || def[i] == Unknown || known[i])
                continue;
            const Ins &s = ops[def[i] - 1];
            if (s.op == Copy && s.args[0].tag == 1) {
                value[i] = bits(literal(bits(s.args[0]), 8 * bytes(s.args[2])));
                known[i] = 1;
                changed = true;
            }
        }
        return changed;
    }
    __device__ void rewrite(Image x, const Item &f, Ins &s, Counts *counts) const {
        for (U i = 0; i < arity(s); ++i) {
            Arg &a = s.args[i];
            if (direct(x, f, a) && known[a.a]) {
                U n = bytes(a);
                a = literal(value[a.a], n * 8);
                a.d = n;
                atomicAdd(&counts->copies, 1);
            }
        }
        Arg &a = s.args[0], &b = s.args[1];
        if (s.op >= Add && s.op <= Ge) {
            s.width = bytes(s.args[2]) * 8;
            if (fold(s)) {
                a.d = s.width / 8;
                atomicAdd(&counts->folded, 1);
            }
        } else if (s.op == Branch && a.tag == 1 && b.tag == 1) {
            s.op = Goto;
            if (bits(a) != bits(b))
                s.aux = s.other;
            atomicAdd(&counts->branches, 1);
        } else if (s.op == Assert && a.tag == 1 && bits(a) == s.other) {
            s.op = Goto;
            atomicAdd(&counts->proved, 1);
        }
    }
};

// For 0 <= x < 2^32 and 1 < d < 2^32, x * ceil(2^64/d) / 2^64
// exceeds x/d by less than 2^-32, strictly less than 1/d. Truncating
// to the high 64 bits gives the exact quotient. Preserve d for MSUB.
__device__ void reduce(Ins &s, Counts *counts) {
    Arg &b = s.args[1];
    if ((s.op != Div && s.op != Rem) || b.tag != 1 || !bits(b))
        return;
    Wide d = bits(b);
    if (!(d & (d - 1))) {
        Wide rhs = s.op == Div ? __ffsll(d) - 1 : d - 1;
        s.op = s.op == Div ? Shr : And;
        b = literal(rhs, s.aux);
        b.d = s.aux / 8;
    } else if (s.aux <= 32 && !b.b) {
        Wide reciprocal = ~Wide(0) / d + 1;
        s.width = Reciprocal;
        s.dst = U(reciprocal);
        s.other = U(reciprocal >> 32);
    } else
        return;
    atomicAdd(&counts->reductions, 1);
}

__global__ void optimize(Image x, U *p, Counts *counts) {
    if (x.rejected() || blockIdx.x >= x.h().items) return;
    const Item &f = x.item(blockIdx.x);
    if (f.kind != 1)
        return;
    __shared__ Facts facts;
    auto *ops = reinterpret_cast<Ins *>(p + f.body);
    for (U i = threadIdx.x; i < f.locals; i += blockDim.x) {
        facts.def[i] = i && i <= f.argc ? Unknown : 0;
        facts.known[i] = 0;
    }
    __syncthreads();
    for (U pc = threadIdx.x; pc < f.count; pc += blockDim.x)
        facts.define(x, f, ops[pc], pc);
    __syncthreads();
    // Alternate immutable snapshots and disjoint rewrites. Bounded rounds
    // are a compile-time budget, not a requirement for correctness.
    for (U round = 0; round < 12; ++round) {
        bool changed = facts.publish(f, ops);
        if (!__syncthreads_or(changed) && round)
            break;
        for (U pc = threadIdx.x; pc < f.count; pc += blockDim.x)
            facts.rewrite(x, f, ops[pc], counts);
        __syncthreads();
    }
    for (U pc = threadIdx.x; pc < f.count; pc += blockDim.x) {
        Ins &s = ops[pc];
        reduce(s, counts);
        if (s.op == Goto && x.p[f.blocks + s.aux] == pc + 1) {
            s.op = Dead;
            atomicAdd(&counts->fallthrough, 1);
        }
    }
    if (!threadIdx.x) {
        atomicAdd(&counts->locals, f.locals);
        atomicAdd(&counts->blocks, f.nblocks);
    }
}
} // namespace typed
