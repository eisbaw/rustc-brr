#pragma once
#include "../typed-mir/optimize.hpp"
#include "../whole-lexer/image.hpp"

namespace ssa {
constexpr U None = ~0u;
__device__ U end(Image x, const Item &f, U bb) {
    return bb + 1 == f.nblocks ? f.count : x.block_map(f)[bb + 1];
}
__device__ bool direct(Image x, const Item &f, Arg a) {
    return a.tag == 8 && a.a < f.locals && !a.b && !a.c && scalar(bytes(a)) &&
           size_of(local_type(x, f, a.a)) == bytes(a);
}
__device__ bool simple(Image x, const Item &f, Arg a) {
    return direct(x, f, a) || canonical_literal(a);
}
__device__ bool pure(Image x, const Item &f, const Ins &s) {
    return s.op >= Copy && s.op <= Ge && s.aux != 128 && direct(x, f, s.args[2]) &&
           simple(x, f, s.args[0]) && (s.op == Copy || simple(x, f, s.args[1]));
}

// Pure single-expression summaries. Return copies are looked through but
// widening, implicit ABI pairs, mutable arguments and trapping ops are barriers.
// One immutable snapshot per symbol is consumed by all its callers.
__global__ void summaries(Image x, Ins *table) {
    U id = blockIdx.x * blockDim.x + threadIdx.x;
    if (x.rejected() || id >= x.h().items)
        return;
    auto &f = x.item(id);
    table[id] = {};
    if (f.kind != 1 || f.nblocks != 1 || f.count < 2 || f.count > 16 ||
        x.ins(f, f.count - 1).op != Return)
        return;
    if (!scalar(size_of(local_type(x, f, 0))) || second_size(local_type(x, f, 0)))
        return;
    // Reverse-substitute full-width moves feeding the returning expression.
    // Permit scalar-pair projections only at ABI component boundaries.
    Ins result = x.ins(f, f.count - 2);
    if (!pure(x, f, result) || result.args[2].a || result.op == Div || result.op == Rem)
        return;
    for (U j = f.count - 2; j > 0; --j) {
        auto &s = x.ins(f, j - 1);
        auto src = s.args[0], dst = s.args[2];
        if (s.op != Copy || !direct(x, f, dst) || dst.a <= f.argc || bytes(src) != bytes(dst) ||
            (src.tag != 1 && (src.tag != 8 || src.c)))
            return;
        for (U k = 0; k < arity(result); ++k) {
            auto &use = result.args[k];
            if (use.tag == 8 && use.a == dst.a) {
                if (use.b || bytes(use) != bytes(dst))
                    return;
                use = src;
            }
        }
    }
    for (U k = 0; k < arity(result); ++k) {
        auto v = result.args[k];
        if (v.tag != 8)
            continue;
        if (!v.a || v.a > f.argc)
            return;
        U t = local_type(x, f, v.a);
        if (!((v.b == 0 && bytes(v) == first_size(t)) ||
              (v.b == second_offset(t) && bytes(v) == second_size(t))))
            return;
    }
    table[id] = result;
}

// One-for-one expansion only. A non-fallthrough edge needs an additional
// instruction and thus cannot use this capacity-preserving transform.
__device__ void substitute(Image x, const Item &f, Ins &call, const Ins *table, U bb) {
    if (call.op != Call || call.aux != bb + 1 || x.h().magic == WideMir)
        return;
    Ins s = table[call.other];
    if (!s.op)
        return;
    for (U i = 0; i < call.width; ++i)
        if (!simple(x, f, call.args[i]))
            return;
    for (U i = 0; i < arity(s); ++i) {
        Arg &v = s.args[i];
        if (v.tag != 8)
            continue;
        Arg arg = call.args[v.a - 1];
        if (arg.tag == 1) {
            Wide bits_value = bits(arg) >> (v.b * 8);
            arg = literal(bits_value, bytes(v) * 8);
            arg.d = bytes(v);
        } else {
            arg.b = v.b;
            arg.d = bytes(v);
        }
        v = arg;
    }
    s.args[2].a = call.dst;
    call = s;
    atomicAdd(&x.stats->inlined, 1u);
}

// Only move pure independent operations inside a basic block. Schedule
// long-latency operations early, respecting all RAW, WAR and WAW hazards.
__device__ U latency(const Ins &s) {
    return s.op == Div || s.op == Rem ? 16 : s.op == Mul ? 4 : s.op >= Eq ? 2 : 1;
}
__device__ bool reads(const Ins &s, U id) {
    for (U i = 0; i < arity(s); ++i)
        if (s.args[i].tag == 8 && s.args[i].a == id)
            return true;
    return false;
}
__device__ void schedule(Image x, const Item &f, Ins *ops, U begin, U stop) {
    for (U pc = begin; pc < stop; pc++) {
        if (!pure(x, f, ops[pc]) || latency(ops[pc]) == 1)
            continue;
        for (U j = pc; j > begin && pc - j < 6; --j) {
            auto &a = ops[j - 1], &b = ops[j];
            if (!pure(x, f, a) || latency(a) >= latency(b) || a.args[2].a == b.args[2].a ||
                reads(a, b.args[2].a) || reads(b, a.args[2].a))
                break;
            Ins t = a;
            a = b;
            b = t;
            atomicAdd(&x.stats->reordered, 1u);
        }
    }
}

struct Facts {
    U defs[1024], uses[1024], jump[1024];
    __device__ void ban(U i) { atomicExch(defs + i, None); }
    __device__ void use(Arg a, bool escape = false) {
        if (a.tag != 8 && a.tag != 9)
            return;
        if (a.tag == 8 && escape)
            ban(a.a);
        atomicAdd(uses + a.a, 1u);
        if (a.c)
            atomicAdd(uses + a.c - 1, 1u);
    }
    __device__ void scan(Image x, const Item &f, const Ins &s, U pc) {
        if (s.op == Dead)
            return;
        const bool w = x.h().magic == WideMir;
        Arg a = s.args[0], b = s.args[1], d = s.args[2];
        if (s.op == Call) {
            for (U i = 0; i < s.width; i++)
                use(s.args[i]);
            ban(s.dst);
            return;
        }
        if (s.op == Return) {
            atomicAdd(uses, 1u);
            return;
        }
        if (s.op == Aggregate || s.op == wide::Invoke || s.op == wide::Check ||
            wide::intrinsic(s.op)) {
            U at = s.op == Aggregate ? s.aux : wide::intrinsic(s.op) ? s.other : b.tag;
            for (U i = 0; i < s.width; i++) {
                auto p = w ? wide::part(x, at, i) : field(x, f, at + i);
                use(p.value, w && s.op != Aggregate && p.offset == wide::Indirect);
            }
            if (s.op == wide::Check || (s.op == wide::Invoke && s.other == None))
                use(a);
        } else if (s.op == Assert) {
            use(a);
            use(b);
            use(d);
        } else if (s.op == Branch || (s.op >= Add && s.op <= Ge) || s.op == Offset ||
                   s.op == wide::Unsize || s.op == wide::CheckedAdd || s.op == wide::CheckedMul) {
            use(a);
            use(b);
        } else if (s.op == Copy || s.op == Metadata || s.op == Panic || s.op == wide::Switch ||
                   s.op == wide::Not || s.op == Address || s.op == wide::Drop ||
                   s.op == wide::Discriminant || s.op == wide::Subslice)
            use(a, s.op == Address || s.op == wide::Drop);
        const bool writes = s.op < Return || (s.op >= Aggregate && s.op <= Metadata) ||
                            (s.op >= wide::Discriminant && s.op <= wide::Zero) ||
                            wide::intrinsic(s.op) || s.op == wide::Invoke ||
                            s.op == wide::CheckedMul || s.op == wide::Subslice;
        if (!writes)
            return;
        if (d.tag != 8) {
            use(d);
            return;
        }
        if (d.c)
            atomicAdd(uses + d.c - 1, 1u);
        if (d.b || d.c || bytes(d) != size_of(local_type(x, f, d.a)) ||
            atomicCAS(defs + d.a, 0u, pc + 1))
            ban(d.a);
    }

    // Only immutable inputs can replace a snapshot. Loop-carried values
    // are not immutable even if a single instruction defines them, so use
    // literal or unassigned parameter sources only.
    __device__ void project(Image x, const Item &f, const Ins *ops, Arg &a) {
        if (a.tag != 8 || a.c || !scalar(bytes(a)) || a.a <= f.argc)
            return;
        U def = defs[a.a];
        if (!def || def == None)
            return;
        auto &s = ops[def - 1];
        Arg value{};
        if (s.op == Copy && !a.b && bytes(a) == bytes(s.args[2]) &&
            (!s.dst || x.h().magic != WideMir))
            value = s.args[0];
        else if (s.op == Aggregate && (x.h().magic != WideMir || !s.other)) {
            for (U j = 0; j < s.width; j++) {
                auto &p = x.h().magic == WideMir ? wide::part(x, s.aux, j) : field(x, f, s.aux + j);
                if (a.b == p.offset && bytes(p.value) == bytes(a)) {
                    if (value.tag) return; // multiple fields cover the same bytes
                    value = p.value;
                } else if (a.b < p.offset + bytes(p.value) && p.offset < a.b + bytes(a))
                    return;
            }
        } else
            return;
        if (!simple(x, f, value) || bytes(value) != bytes(a))
            return;
        if (value.tag == 8 && (!value.a || value.a > f.argc || defs[value.a]))
            return;
        atomicSub(uses + a.a, 1u);
        a = value;
        atomicAdd(s.op == Copy ? &x.stats->propagated : &x.stats->promoted, 1u);
    }
    __device__ bool removable(Image x, const Item &f, const Ins &s, U pc) {
        Arg d = s.args[2];
        if (d.tag != 8 || d.a <= f.argc || d.a >= f.locals || defs[d.a] != pc + 1 || uses[d.a])
            return false;
        if (s.op == Aggregate) {
            for (U j = 0; j < s.width; ++j)
                if (!simple(
                        x, f,
                        (x.h().magic == WideMir ? wide::part(x, s.aux, j) : field(x, f, s.aux + j))
                            .value))
                    return false;
            return true;
        }
        return pure(x, f, s);
    }
    __device__ U follow(U bb, Counts *stats) {
        for (U j = 0; j < 8 && bb < 1024 && jump[bb] != None && jump[bb] != bb; ++j) {
            bb = jump[bb];
            atomicAdd(&stats->threaded, 1u);
        }
        return bb;
    }
};

__device__ void transform_block(U id, Image x, U *input, const Ins *table) {
    U lane = threadIdx.x, stride = blockDim.x;
    if (x.rejected() || id >= x.h().items)
        return;
    auto &f = x.item(id);
    if (f.kind != 1)
        return;
    __shared__ Facts facts;
    Ins *ops = x.rewrite(input, f);
    for (U j = lane; j < f.locals; j += stride)
        facts.uses[j] = facts.defs[j] = 0;
    for (U bb = lane; bb < f.nblocks; bb += stride) {
        U last = end(x, f, bb) - 1;
        Ins &s = ops[last];
        if (table)
            substitute(x, f, s, table, bb);
        if (f.nblocks <= 1024) {
            U jump = None;
            if (last == x.block_map(f)[bb]) {
                if (s.op == Goto)
                    jump = s.aux;
                if (s.op == Dead && bb + 1 < f.nblocks)
                    jump = bb + 1;
            }
            facts.jump[bb] = jump;
        }
    }
    __syncthreads();
    if (x.policy & Scalars) {
        if (x.h().magic == WideMir)
            for (U j = lane; j < f.argc; j += stride)
                facts.use(wide::part(x, x.layouts(f)[f.locals + 1], j).value, true);
        for (U pc = lane; pc < f.count; pc += stride)
            facts.scan(x, f, ops[pc], pc);
        __syncthreads();
        // Producers (Copy and Aggregate) are immutable in this epoch.
        for (U pc = lane; pc < f.count; pc += stride) {
            auto &s = ops[pc];
            if ((s.op >= Add && s.op <= Ge) || s.op == Branch || s.op == Offset) {
                facts.project(x, f, ops, s.args[0]);
                facts.project(x, f, ops, s.args[1]);
            } else if (s.op == wide::Switch || s.op == Assert || s.op == wide::Check)
                facts.project(x, f, ops, s.args[0]);
        }
        __syncthreads();
        for (U pc = lane; pc < f.count; pc += stride) {
            if (facts.removable(x, f, ops[pc], pc)) {
                ops[pc].op = Dead;
                atomicAdd(&x.stats->erased, 1u);
            }
        }
        __syncthreads();
    }
    for (U bb = lane; bb < f.nblocks; bb += stride) {
        U begin = x.block_map(f)[bb], last = end(x, f, bb) - 1;
        if (x.policy & Loops) {
            // Thread empty latches and preheaders. No block deletion or
            // renumbering, no motion across panic or observable memory.
            auto &s = ops[last];
            if (f.nblocks <= 1024) {
                if (s.op == Goto || s.op == Branch || s.op == Call || s.op == Assert ||
                    (s.op >= wide::Switch && s.op <= wide::Invoke))
                    s.aux = facts.follow(s.aux, x.stats);
                if (s.op == Branch)
                    s.other = facts.follow(s.other, x.stats);
            }
            // Strength-reduce unsigned modular multiplies in loop bodies
            // and straight-line code. Never alter checked multiplication.
            for (U pc = begin; pc <= last; ++pc) {
                auto &op = ops[pc];
                if (op.op != Mul || !pure(x, f, op) || op.aux != 8 * bytes(op.args[0]))
                    continue;
                auto &rhs = op.args[1];
                Wide k = bits(rhs);
                if (rhs.tag != 1 || !k || (k & (k - 1)) || U(__ffsll(k)) > op.aux)
                    continue;
                op.op = Shl;
                rhs = {1, U(__ffsll(k) - 1), 0, 0, bytes(rhs)};
                atomicAdd(&x.stats->reduced, 1u);
            }
        }
        if (x.policy & Schedule)
            schedule(x, f, ops, begin, last);
    }
}

__global__ void transform(Image x, U *input, const Ins *table) {
    transform_block(blockIdx.x, x, input, table);
}
} // namespace ssa
