#pragma once
#include "../whole-backend/image.hpp"

// Counts accompany the final object only. No intermediate host decisions.
struct Counts {
    U folded, copies, branches, proved, rejected, unreachable, dead, fallthrough;
    U locals, packed, blocks;
    union {
        U removed_blocks;
        U reductions; // GPU4
    };
};
__device__ U arity(const Ins &s) {
    if (s.op == Call)
        return s.width;
    if (s.op == Copy || s.op == Assert)
        return 1;
    return (s.op >= Add && s.op <= Ge) || s.op == Branch ? 2 : 0;
}
__device__ Wide bits(Arg a) { return a.a | (Wide(a.b) << 32); }
__device__ Arg literal(Wide x, U width) {
    if (width < 64)
        x &= (Wide(1) << width) - 1;
    return {1, U(x), U(x >> 32), 0, 0};
}

// Only forward literals and equal-width copies with a still-valid source.
// Bound the search so an enormous single basic block does not cost O(n^2).
__device__ bool forward(Ins *ops, const U *widths, U begin, U pc, Arg &arg) {
    if (arg.tag != 0 && arg.tag != 6)
        return false;
    for (U j = pc; j > begin && pc - j < 32;) {
        const Ins &def = ops[--j];
        if (def.dst != arg.a)
            continue;
        if (def.op != Copy)
            return false;
        Arg src = def.args[0];
        if (arg.tag == 6 && src.tag == 7) {
            arg = literal(src.b, 64);
            return true;
        }
        if (arg.tag == 0 && src.tag == 1) {
            arg = def.width == 128 ? src : literal(bits(src), def.width);
            return true;
        }
        if (src.tag != 0 || def.width != widths[src.a])
            return false;
        for (U k = j + 1; k < pc; ++k)
            if (ops[k].dst == src.a)
                return false;
        arg.a = src.a;
        return true;
    }
    return false;
}
__device__ bool fold(Ins &s) {
    if (s.op < Add || s.op > Ge || s.aux == 128 || s.width == 128 || s.args[0].tag != 1 ||
        s.args[1].tag != 1)
        return false;
    Wide a = bits(s.args[0]), b = bits(s.args[1]), result;
    switch (s.op) {
    case Add:
        result = a + b;
        break;
    case Sub:
        result = a - b;
        break;
    case Mul:
        result = a * b;
        break;
    case Div:
    case Rem:
        if (!b)
            return false;
        result = s.op == Div ? a / b : a % b;
        break;
    case And:
        result = a & b;
        break;
    case Or:
        result = a | b;
        break;
    case Xor:
        result = a ^ b;
        break;
    case Shl:
        result = a << (b & (s.aux - 1));
        break;
    case Shr:
        result = a >> (b & (s.aux - 1));
        break;
    case Eq:
        result = a == b;
        break;
    case Ne:
        result = a != b;
        break;
    case Lt:
        result = a < b;
        break;
    case Le:
        result = a <= b;
        break;
    case Gt:
        result = a > b;
        break;
    case Ge:
        result = a >= b;
        break;
    default:
        return false;
    }
    s.op = Copy;
    s.args[0] = literal(result, s.width);
    return true;
}

__device__ void propagate(Ins *ops, const U *widths, U begin, U end, Counts *counts) {
    for (U pc = begin; pc < end; pc++) {
        Ins &s = ops[pc];
        for (U a = 0; a < arity(s); a++)
            if (forward(ops, widths, begin, pc, s.args[a]))
                atomicAdd(&counts->copies, 1);
        if (fold(s))
            atomicAdd(&counts->folded, 1);
        if (s.op == Branch && s.args[0].tag == 1 && s.args[1].tag == 1) {
            s.op = Goto;
            if (bits(s.args[0]) != bits(s.args[1]))
                s.aux = s.other;
            atomicAdd(&counts->branches, 1);
        }
        if (s.op == Assert && s.args[0].tag == 1 && bits(s.args[0]) == s.other) {
            s.op = Goto;
            atomicAdd(&counts->proved, 1);
        }
    }
}

// A function has at most 250 locals. Only basic block boundaries need
// live-in sets. Two independent generations avoid racing another warp's
// reads, including for self-loops and irreducible control flow.
struct Locals {
    U mask[8];
    __device__ void insert(U id) { mask[id >> 5] |= 1u << (id & 31); }
    __device__ bool remove(U id) {
        U bit = 1u << (id & 31);
        U old = mask[id >> 5];
        mask[id >> 5] = old & ~bit;
        return old & bit;
    }
    __device__ bool merge(const Locals &other) {
        bool changed = false;
        for (U j = 0; j < 8; j++) {
            changed |= (other.mask[j] & ~mask[j]) != 0;
            mask[j] |= other.mask[j];
        }
        return changed;
    }
};
struct Flow {
    U reachable;
    Locals live[2];
};

__device__ bool has_target(U op) {
    return op == Goto || op == Branch || op == Call || op == Assert;
}
__device__ bool uses_local(Arg a) { return a.tag != 1 && a.tag != 2; }

// Dead assignments do not make operands live. Calls always count as effects.
// Every other accepted assignment is pure and can only read immutable data.
__device__ Locals transfer(Ins *ops, U begin, U end, Flow *blocks, U gen, Counts *erase) {
    const auto &term = ops[end - 1];
    Locals live{};
    if (has_target(term.op))
        live = blocks[term.aux].live[gen];
    if (term.op == Branch)
        live.merge(blocks[term.other].live[gen]);
    if (term.op == Return)
        live.insert(0);
    for (U pc = end; pc > begin;) {
        Ins &s = ops[--pc];
        if (s.op < Return || s.op == Call) {
            if (!live.remove(s.dst) && s.op != Call) {
                if (erase) {
                    s.op = Dead;
                    atomicAdd(&erase->dead, 1);
                }
                continue;
            }
        }
        for (U i = 0; i < arity(s); i++) {
            Arg arg = s.args[i];
            if (uses_local(arg))
                live.insert(arg.a);
            if (arg.tag == 4)
                live.insert(arg.b);
        }
    }
    return live;
}

// One CUDA block per mono item, striding over MIR blocks. The host retains
// the original request for the receipt. Only the device copy is rewritten.
__global__ void optimize(U *words, Flow *space, Counts *counts) {
    auto &d = reinterpret_cast<Item *>(words + 6)[blockIdx.x];
    if (d.kind != 1)
        return;
    auto *ops = reinterpret_cast<Ins *>(words + d.body);
    auto *types = words + d.types;
    const auto *starts = words + d.blocks;
    auto *blocks = space + d.first; // nblocks <= count
    U lane = threadIdx.x;
    auto limit = [&](U b) { return b + 1 == d.nblocks ? d.count : starts[b + 1]; };
    for (U b = lane; b < d.nblocks; b += blockDim.x) {
        blocks[b] = {};
        blocks[b].reachable = b == 0;
        propagate(ops, types, starts[b], limit(b), counts);
    }
    __syncthreads();

    bool changed;
    do {
        changed = false;
        for (U b = lane; b < d.nblocks; b += blockDim.x) {
            if (!atomicAdd(&blocks[b].reachable, 0))
                continue;
            auto &s = ops[limit(b) - 1];
            if (has_target(s.op))
                changed |= !atomicExch(&blocks[s.aux].reachable, 1);
            if (s.op == Branch)
                changed |= !atomicExch(&blocks[s.other].reachable, 1);
        }
    } while (__syncthreads_or(changed));

    U gen = 0;
    do {
        changed = false;
        for (U b = lane; b < d.nblocks; b += blockDim.x) {
            if (!blocks[b].reachable)
                continue;
            Locals next = transfer(ops, starts[b], limit(b), blocks, gen, nullptr);
            Locals prev = blocks[b].live[gen];
            changed |= prev.merge(next);
            blocks[b].live[gen ^ 1] = next;
        }
        gen ^= 1;
    } while (__syncthreads_or(changed));

    for (U b = lane; b < d.nblocks; b += blockDim.x) {
        U begin = starts[b], end = limit(b);
        if (!blocks[b].reachable) {
            for (U pc = begin; pc < end; pc++)
                ops[pc].op = Dead;
            atomicAdd(&counts->unreachable, end - begin);
            atomicAdd(&counts->removed_blocks, 1);
            continue;
        }
        transfer(ops, begin, end, blocks, gen, counts);
        auto &term = ops[end - 1];
        if (term.op == Assert)
            atomicAdd(&counts->rejected, 1);
        if (term.op == Goto && term.aux == b + 1) {
            term.op = Dead;
            atomicAdd(&counts->fallthrough, 1);
        }
    }

    // Repack frame slots in declaration order. ABI positions cannot move.
    __shared__ U slots[250];
    for (U j = lane; j < d.locals; j += blockDim.x)
        slots[j] = j <= d.argc;
    __syncthreads();
    for (U pc = lane; pc < d.count; pc += blockDim.x) {
        const Ins &s = ops[pc];
        if (!s.op)
            continue;
        if (s.op < Return || s.op == Call)
            atomicExch(&slots[s.dst], 1);
        for (U i = 0; i < arity(s); i++) {
            auto a = s.args[i];
            if (uses_local(a))
                atomicExch(&slots[a.a], 1);
            if (a.tag == 4)
                atomicExch(&slots[a.b], 1);
        }
    }
    __syncthreads();
    if (!lane) {
        U used = 0;
        for (U j = 0; j < d.locals; ++j) {
            if (slots[j]) {
                slots[j] = used;
                types[used++] = types[j];
            }
        }
        atomicAdd(&counts->blocks, d.nblocks);
        atomicAdd(&counts->locals, d.locals);
        atomicAdd(&counts->packed, used);
        d.locals = used;
    }
    __syncthreads();
    for (U pc = lane; pc < d.count; pc += blockDim.x) {
        Ins &s = ops[pc];
        if (!s.op)
            continue;
        if (s.op < Return || s.op == Call)
            s.dst = slots[s.dst];
        for (U i = 0; i < arity(s); i++) {
            auto &a = s.args[i];
            if (uses_local(a))
                a.a = slots[a.a];
            if (a.tag == 4)
                a.b = slots[a.b];
        }
    }
}
