#pragma once
#include "../whole-backend/image.hpp"

// Register zero denotes a spill. A wide local has two consecutive registers.
// This is an analysis of the entire function after device optimization.
namespace alloc {
constexpr U Limit = 1024;
constexpr U Words = Limit / 32;
struct Block {
    U gen[Words], kill[Words], live[2][Words];
};
struct Registers {
    U reg[Limit], saved;
};
enum : U { Pin = 1, Across = 2, Pair = 4 };
struct Ranges {
    U first[Limit], last[Limit], flags[Limit];

    __device__ void touch(U l, U pc, U flag = 0) {
        atomicMin(first + l, pc);
        atomicMax(last + l, pc);
        if (flag)
            atomicOr(flags + l, flag);
    }
};

// One lane per basic block builds upward exposed uses and kills in forward
// order. Address-taken or partially accessed locals keep their stack homes.
struct Scan {
    Image x;
    const Item &f;
    Block &block;
    Ranges &ranges;
    U pc;
    __device__ void use(U l, U flag = 0) {
        ranges.touch(l, pc, flag);
        U word = l >> 5, bit = 1u << (l & 31);
        block.gen[word] |= bit & ~block.kill[word];
    }
    __device__ void def(U l, U flag = 0) {
        ranges.touch(l, pc, flag);
        block.kill[l >> 5] |= 1u << (l & 31);
    }
    __device__ void place(const Arg &a, U flag = 0, bool write = false) {
        if (a.tag != 8 && a.tag != 9)
            return;
        if (a.c)
            use(a.c - 1);
        if (a.tag == 9) {
            use(a.a);
            return;
        }
        if (a.b || a.c || bytes(a) != size_of(local_type(x, f, a.a)))
            flag |= Pin;
        if (write)
            def(a.a, flag);
        else
            use(a.a, flag);
    }
    __device__ void instruction(const Ins &s, bool memory) {
        if (s.op == Dead)
            return;
        if (s.op == Return)
            use(0);
        const auto &a = s.args[0];
        const auto &dst = s.args[2];
        if (memory) {
            if (s.op == Aggregate) {
                for (U j = 0; j < s.width; ++j)
                    place(field(x, f, s.aux + j).value);
                place(dst, Pin, true);
            } else if (s.op == Call) {
                auto &callee = x.item(s.other);
                for (U i = 0; i < s.width; ++i) {
                    U t = local_type(x, callee, i + 1);
                    place(s.args[i], second_size(t) && size_of(t) != 16 ? Pin : 0);
                }
                U t = local_type(x, callee, 0);
                def(s.dst, second_size(t) && size_of(t) != 16 ? Pin : 0);
            } else if (s.op < Return || s.op == Address || s.op == Metadata || s.op == Offset) {
                place(a, s.op == Address ? Pin : 0);
                if (s.op != Copy && s.op != Address && s.op != Metadata)
                    place(s.args[1]);
                place(dst, 0, true);
            } else if (s.op == Branch || s.op == Assert || s.op == Panic) {
                place(a);
                if (s.op != Panic)
                    place(s.args[1]);
                if (s.op == Assert)
                    place(dst);
            }
        } else {
            U nargs = s.op == Call                      ? s.width
                      : s.op == Copy || s.op == Assert  ? 1
                      : s.op < Return || s.op == Branch ? 2
                                                        : 0;
            for (U i = 0; i < nargs; ++i) {
                auto &v = s.args[i];
                if (v.tag != 1 && v.tag != 2)
                    use(v.a);
                if (v.tag == 4)
                    use(v.b);
            }
            if (s.op < Return || s.op == Call)
                def(s.dst);
        }
    }
};

__device__ U successors(const Ins &term, Block *blocks, U b, U count, U gen, U w) {
    // Removed fallthrough gotos still carry the next block's live set.
    if (term.op == Dead && b + 1 < count)
        return blocks[b + 1].live[gen][w];
    if (term.op == Branch)
        return blocks[term.aux].live[gen][w] | blocks[term.other].live[gen][w];
    if (term.op == Goto || term.op == Call || term.op == Assert)
        return blocks[term.aux].live[gen][w];
    return 0;
}

__device__ void allocate(Image x, const Item &f, Block *space, Registers &out, bool memory) {
    U lane = threadIdx.x, stride = blockDim.x;
    for (U l = lane; l < f.locals; l += stride)
        out.reg[l] = 0;
    if (!lane)
        out.saved = 0;
    __syncthreads();
    if (!space)
        return;
    auto *blocks = space + f.first;
    __shared__ Ranges ranges;
    __shared__ U order[Limit];
    const U nw = (f.locals + 31) / 32;
    auto limit = [&](U b) { return b + 1 == f.nblocks ? f.count : x.p[f.blocks + b + 1]; };
    for (U l = lane; l < f.locals; l += stride) {
        U t = local_type(x, f, l), n = memory ? size_of(t) : t == 128 ? 16 : 8;
        ranges.flags[l] = n == 16 ? Pair : (n == 1 || n == 2 || n == 4 || n == 8) ? 0 : Pin;
        if (memory && l <= f.argc && second_size(t) && n != 16)
            ranges.flags[l] |= Pin;
        ranges.first[l] = (l && l <= f.argc) ? 0 : ~0u;
        ranges.last[l] = 0;
    }
    for (U i = lane; i < f.nblocks * nw; i += stride) {
        Block &bb = blocks[i / nw];
        U w = i % nw;
        bb.gen[w] = bb.kill[w] = bb.live[0][w] = 0;
    }
    __syncthreads();
    for (U b = lane; b < f.nblocks; b += stride) {
        Scan scan{x, f, blocks[b], ranges, x.p[f.blocks + b]};
        for (; scan.pc < limit(b); ++scan.pc)
            scan.instruction(x.ins(f, scan.pc), memory);
    }
    __syncthreads();
    U gen = 0;
    bool changed;
    do {
        changed = false;
        for (U i = lane; i < f.nblocks * nw; i += stride) {
            U b = i / nw, w = i % nw;
            auto &bb = blocks[b];
            U live = successors(x.ins(f, limit(b) - 1), blocks, b, f.nblocks, gen, w);
            U next = bb.gen[w] | (live & ~bb.kill[w]);
            changed |= next != bb.live[gen][w];
            bb.live[gen ^ 1][w] = next;
        }
        gen ^= 1;
    } while (__syncthreads_or(changed));
    for (U i = lane; i < f.nblocks * nw; i += stride) {
        U b = i / nw, w = i % nw, end = limit(b) - 1;
        auto &term = x.ins(f, end);
        U in = blocks[b].live[gen][w];
        U live = successors(term, blocks, b, f.nblocks, gen, w);
        for (U bits = in; bits; bits &= bits - 1)
            ranges.touch(w * 32 + __ffs(bits) - 1, x.p[f.blocks + b]);
        for (U bits = live; bits; bits &= bits - 1) {
            U l = w * 32 + __ffs(bits) - 1;
            ranges.touch(l, end, term.op == Call && l != term.dst ? Across : 0);
        }
    }
    __syncthreads();

    // Deterministic bitonic sort by first program point, then local id.
    // The image cap bounds operation indices below 2^20.
    U count = 1;
    while (count < f.locals)
        count *= 2;
    for (U i = lane; i < count; i += stride)
        order[i] = i >= f.locals || ranges.first[i] == ~0u || (ranges.flags[i] & Pin)
                       ? ~0u
                       : (ranges.first[i] << 10) | i;
    __syncthreads();
    for (U size = 2; size <= count; size *= 2) {
        for (U dist = size / 2; dist; dist /= 2) {
            for (U i = lane; i < count; i += stride) {
                U j = i ^ dist;
                if (i < j) {
                    U a = order[i], b = order[j];
                    order[i] = (i & size) ? max(a, b) : min(a, b);
                    order[j] = (i & size) ? min(a, b) : max(a, b);
                }
            }
            __syncthreads();
        }
    }

    // One linear scan per function. Scratch GPRs are x0..x2 (typed x0..x7)
    // and x9..x17. Never allocate x18, x29 or x30.
    if (!lane) {
        U free_at[29]{};
        U top = 19;
        for (U i = 0; i < count && order[i] != ~0u; ++i) {
            U l = order[i] & (Limit - 1);
            U need = (ranges.flags[l] & Pair) ? 2 : 1;
            U first = ranges.flags[l] & Across ? 19 : memory ? 8 : 3;
            for (U r = first; r + need <= 29; ++r) {
                if (r + need > 9 && r < 19)
                    continue;
                if (free_at[r] > ranges.first[l] || (need == 2 && free_at[r + 1] > ranges.first[l]))
                    continue;
                out.reg[l] = r;
                if (r >= 19)
                    top = max(top, r + need);
                for (U j = 0; j < need; ++j)
                    free_at[r + j] = ranges.last[l] + 1;
                break;
            }
        }
        out.saved = (top - 19 + 1) / 2;
    }
    __syncthreads();
}
} // namespace alloc
