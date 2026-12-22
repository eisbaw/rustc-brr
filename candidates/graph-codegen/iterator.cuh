#pragma once
// Included inside quality, after selector validation and register forwarding.
// Reuse the trace scratch before layout. Count final transfers rather than
// HIR sites, including the x17-addressed upper half of the original frame.
namespace graph_codegen {
constexpr U Groups = 2 * Slots / 32, Upper = 0x914023f1, Ret = 0xd65f03c0;
static_assert(MaxPCs >= 2 * Groups);

MIR_HD inline void mark(U &bits, U mask) {
#ifdef __CUDA_ARCH__
    atomicOr(&bits, mask);
#else
    bits |= mask;
#endif
}
MIR_HD inline U count(U x) {
#ifdef __CUDA_ARCH__
    return __popc(x);
#else
    return __builtin_popcount(x);
#endif
}
struct Map {
    U *bits;
    MIR_HD void touch(U i) { mark(bits[i / 32], 1u << (i % 32)); }
    MIR_HD U rank(U i) const { return bits[Groups + i / 32] + count(bits[i / 32] & ((1u << (i % 32)) - 1)); }
};

MIR_HD inline bool address(U word) {
    U rd = word & 31;
    return rd != 31 && word == (0x8b2063e0 | (rd << 16) | rd);
}
MIR_HD inline bool transfer(U word) { return stackOp(word) == Load || stackOp(word) == Store; }
MIR_HD inline U move(U dst, U src) { return 0xaa0003e0 | (src << 16) | dst; }

// Selector-local branch sequences remain intact. safeFragment already
// protects direct SP transfers and both halves of address materialization.
// Every private return has the same four word suffix before this pass.
MIR_HD inline void rewrite(Context w, U pc, Map map, U frame, U promoted) {
    auto &f = w.fragments[pc];
    U n = 0, edge = 0;
    for (U j = 0; j < f.count; ++j) {
        U word = f.words[j];
        if (j + 4 == f.count && f.words[j + 3] == Ret && word == (Load | 30)) {
            if (frame < 256)
                f.words[n++] = 0xf84007fe | (frame << 12); // ldr x30,[sp],#frame
            else {
                f.words[n++] = word;
                if (frame < 4096)
                    f.words[n++] = 0x910003ff | (frame << 10);
                else {
                    f.words[n++] = 0xd2800010 | (frame << 5);
                    f.words[n++] = 0x8b3063ff;
                }
            }
            f.words[n++] = Ret;
            break;
        }
        if (j + 1 < f.count && address(f.words[j + 1])) {
            U offset = map.rank(((word >> 5) & 65535) / 8) * 8;
            U rd = word & 31;
            if (offset < 4096)
                f.words[n++] = 0x910003e0 | (offset << 10) | rd;
            else {
                f.words[n++] = 0xd2800000 | (offset << 5) | rd;
                f.words[n++] = f.words[j + 1];
            }
            ++j;
            continue;
        }
        if (word == Upper || transfer(word)) {
            bool high = word == Upper;
            if (high)
                word = f.words[++j];
            U i = map.rank(slot(word) + (high ? Slots : 0));
            U rd = word & 31;
            bool load = word & 0x00400000;
            if (i >= HeaderSlots && i < HeaderSlots + promoted) {
                U jreg = i - HeaderSlots;
                U reg = jreg < 2 ? 7 + jreg : jreg < 4 ? 19 - jreg : 10 - jreg;
                f.words[n++] = load ? move(rd, reg) : move(reg, rd);
                continue;
            }
            // Only combine adjacent direct transfers. LDP forbids Rt==Rt2.
            if (!high && i >= HeaderSlots && i < 64 && j + 1 < f.count) {
                U next = f.words[j + 1], rt2 = next & 31;
                if (stackOp(next) == stackOp(word) && (!load || rd != rt2) && map.rank(slot(next)) == i + 1) {
                    f.words[n++] = (load ? 0xa94003e0 : 0xa90003e0) | (i << 15) | (rt2 << 10) | rd;
                    ++j;
                    continue;
                }
            }
            f.words[n++] = (load ? Load : Store) | (i << 10) | rd;
            continue;
        }
        if (edge < f.links && f.edge[edge].offset == j)
            f.edge[edge++].offset = n;
        if (word == 0x94000000)
            for (auto &x : w.meta->xid)
                if (x.pc == pc)
                    x.instruction = n;
        f.words[n++] = word;
    }
    f.count = n;
}

MIR_HD inline void pack(Context w, U b, Scratch &s, U lane, U stride) {
    auto &r = w.reach[b];
    Map map{s.traces.pcs};
    for (U i = lane; i < Groups; i += stride)
        map.bits[i] = i ? 0 : (1u << HeaderSlots) - 1;
    // Bits in invalid are fresh here. Disable promotion for calls, address
    // escapes and ABI entries. The selector never uses x7 and x8, and x17
    // becomes available once all high transfers are converted to direct SP.
    // x16 serves large immediates. x2..x6 can appear in arguments/results.
    constexpr U NoPromotion = 1, Uses16 = 2, Original = 10;
    if (!lane)
        s.invalid = (b == w.plan->root || b == w.meta->callback);
    barrier();
    for (U k = lane; k < r.count; k += stride) {
        auto &f = w.fragments[r.pcs[k]];
        for (U j = 0; j < f.count; ++j) {
            U word = f.words[j];
            if (word == Upper || transfer(word)) {
                bool high = word == Upper;
                if (high)
                    word = f.words[++j];
                map.touch(slot(word) + (high ? Slots : 0));
                if (!high && slot(word) < HeaderSlots &&
                    (word != (Load | 30) || j + 4 != f.count || f.words[j + 3] != Ret))
                    mark(s.invalid, NoPromotion);
                if ((word & 31) >= 2 && (word & 31) <= 6)
                    mark(s.invalid, 1u << (word & 31));
            } else if (address(word)) {
                U base = ((f.words[j - 1] >> 5) & 65535) / 8;
                for (U i = 0; i < Context::LocalWords; ++i)
                    map.touch(base + i);
                mark(s.invalid, NoPromotion);
            } else if (word == 0x94000000)
                mark(s.invalid, NoPromotion);
            else if ((word & 0xffe0001f) == 0xd2800010 && (j + 1 == f.count || f.words[j + 1] != 0x8b3063ff))
                mark(s.invalid, Uses16);
            else if ((word & 0xffe0ffe0) == 0xaa0003e0) {
                U src = (word >> 16) & 31, dst = word & 31;
                if (src >= 2 && src <= 6)
                    mark(s.invalid, 1u << src);
                if (dst >= 2 && dst <= 6)
                    mark(s.invalid, 1u << dst);
            }
        }
    }
    barrier();
    if (!lane) {
        U slots = 0;
        for (U i = 0; i < (r.frame + 255) / 256; ++i) {
            map.bits[Groups + i] = slots;
            slots += count(map.bits[i]);
        }
        // Never introduce new upper-half address pairs into fixed branches.
        // Use the original frame unchanged if the dense set still exceeds 32 KiB.
        if (slots > Slots)
            s.invalid = Original;
        else {
            r.frame = (slots * 8 + 15) & ~15u;
            U limit = (s.invalid & Uses16) ? 3 : 4;
            if (limit == 4)
                while (limit < 9 && !(s.invalid & (1u << (10 - limit))))
                    ++limit;
            s.invalid = (s.invalid & NoPromotion) ? 0 : limit;
            if (s.invalid && slots <= HeaderSlots + s.invalid)
                r.words = 1; // pre-size leaf marker
        }
    }
    barrier();
    if (s.invalid != Original)
        for (U k = lane; k < r.count; k += stride)
            rewrite(w, r.pcs[k], map, r.frame, s.invalid);
    barrier();
}

// Collapse constructor shuffles by symbolic evaluation of MOV and one
// optional pointer sum. Sources remain the incoming values of x0..x6.
// Unknown arithmetic or memory traffic leaves the literal trace intact.
struct Shuffle {
    uint8_t value[18];
    U sum = 0;
    MIR_HD void init() {
        for (U i = 0; i < 18; ++i)
            value[i] = i < 7 ? i : 31;
    }
    MIR_HD bool visit(U word) {
        if (word == 0xd503201f)
            return true;
        U d = word & 31, a = (word >> 5) & 31, b = (word >> 16) & 31;
        if (d >= 18 || b >= 18)
            return false;
        if ((word & 0xffe0ffe0) == 0xaa0003e0) {
            value[d] = value[b];
            return true;
        }
        if ((word & 0xffe0fc00) != 0x8b000000 || a >= 18 || sum || value[a] >= 7 || value[b] >= 7)
            return false;
        sum = 0x8b000011 | (U(value[b]) << 16) | (U(value[a]) << 5);
        value[d] = 17;
        return true;
    }
    MIR_HD U emit(U *out) const {
        U n = 0;
        if (sum)
            out[n++] = sum;
        for (U i = 0; i < 7; ++i) {
            if (value[i] == 31)
                return 0;
            if (value[i] != i)
                out[n++] = move(9 + i, value[i]);
        }
        for (U i = 0; i < 7; ++i)
            if (value[i] != i)
                out[n++] = move(i, 9 + i);
        if (!n)
            out[n++] = 0xd503201f; // keep a valid landing site
        return n;
    }
};

// A second kernel sees immutable marked leaves after every body finished
// register allocation. Copy only an entire linear trace, stripping its
// frame setup (not in the fragments) and its single post-indexed return.
MIR_HD inline void inlineCall(Context w, U pc) {
    auto &f = w.fragments[pc];
    if (f.failure || !f.links || f.edge[0].target < w.m.slots)
        return;
    U callee = f.edge[0].target - w.m.slots, at = f.edge[0].offset;
    if (callee >= w.q.l.bodies || at >= f.count || f.words[at] != 0x94000000)
        return;
    auto &r = w.reach[callee];
    if (r.words != 1 || !r.count || r.pcs[0] != w.skip(w.m.fn[callee].entry))
        return;
    U length = 0, end = 0;
    for (U k = 0; k < r.count; ++k) {
        auto &part = w.fragments[r.pcs[k]];
        if (part.links || part.failure)
            return;
        length += part.count;
        if (part.count && part.words[part.count - 1] == Ret) {
            if (part.count < 2 || part.words[part.count - 2] != (0xf84007fe | (r.frame << 12)))
                return;
            end = k + 1;
            break; // an unreachable trap can follow a terminal
        }
    }
    if (!end)
        return;
    length -= 2;
    U folded[15];
    Shuffle shuffle;
    shuffle.init();
    bool pure = true;
    for (U k = 0; k < end && pure; ++k) {
        auto &part = w.fragments[r.pcs[k]];
        U n = part.count - (k + 1 == end ? 2 : 0);
        for (U j = 0; j < n && pure; ++j)
            pure = shuffle.visit(part.words[j]);
    }
    U simplified = pure ? shuffle.emit(folded) : 0;
    if (simplified && simplified < length)
        length = simplified;
    else
        simplified = 0;
    if (!length || f.count + length - 1 > sizeof(f.words) / sizeof(U))
        return;
    for (U i = f.count; i > at + 1; --i)
        f.words[i + length - 2] = f.words[i - 1];
    if (simplified) {
        for (U j = 0; j < length; ++j)
            f.words[at++] = folded[j];
    } else
        for (U k = 0; k < end; ++k) {
            auto &part = w.fragments[r.pcs[k]];
            U n = part.count - (k + 1 == end ? 2 : 0);
            for (U j = 0; j < n; ++j)
                f.words[at++] = part.words[j];
        }
    f.count += length - 1;
    --f.links;
    for (U i = 0; i < f.links; ++i) {
        f.edge[i] = f.edge[i + 1];
        f.edge[i].offset += length - 1;
    }
}

MIR_HD inline void expand(Context w, U b, U lane, U stride) {
    if (w.out->error || w.plan->live[b] != 1 || w.reach[b].words == 1)
        return;
    auto &r = w.reach[b];
    for (U k = lane; k < r.count; k += stride)
        inlineCall(w, r.pcs[k]);
}
#ifdef __CUDACC__
__global__ void inlineCalls(Context w) { expand(w, blockIdx.x, threadIdx.x, blockDim.x); }
#endif
inline void inlineLeaves(Context w) {
#ifdef __CUDACC__
    inlineCalls<<<w.q.l.bodies, parallel::Threads>>>(w);
#else
    for (U b = 0; b < w.q.l.bodies; ++b)
        expand(w, b, 0, 1);
#endif
}
} // namespace graph_codegen
