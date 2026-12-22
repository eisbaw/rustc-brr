#pragma once
#include "../typed-mir/optimize.hpp"
#include "image.hpp"
#ifdef GPU7_HOT
#include "../program-hot/select.hpp"
#endif

namespace wide {

#ifdef GPU7_NATIVE_QUALITY
constexpr bool native_quality = true;
#else
constexpr bool native_quality = false;
#endif

// Per-function parallel propagation. A full-size local with one constant
// definition and no aliases is safe to replace wherever rustc permits a read.
__device__ void simplify_block(U id, Image x, U *words, Counts *stats) {
    if (x.rejected() || id >= x.h().items)
        return;
    auto &f = x.item(id);
    if (f.kind != 1)
        return;
    U lane = threadIdx.x;
    __shared__ U def[1024], reached[1024];
    auto code = x.rewrite(words, f);
    for (U i = lane; i < f.locals; i += blockDim.x)
        def[i] = 0;
    for (U i = lane; i < f.nblocks; i += blockDim.x)
        reached[i] = !i;
    __syncthreads();
    for (U i = lane; i < f.argc; i += blockDim.x) {
        auto a = part(x, x.layouts(f)[f.locals + 1], i).value;
        if (a.tag == 8)
            atomicExch(def + a.a, ~0u);
    }
    for (U i = lane; i < f.count; i += blockDim.x) {
        auto &s = code[i];
        auto a = s.args[0], d = s.args[2];
        if ((s.op == Address || s.op == Drop) && a.tag == 8)
            atomicExch(def + a.a, ~0u);
        if (d.tag == 8) {
            if (s.op == Copy && !d.b && !d.c && a.tag == 1 && bytes(a) == bytes(d) &&
                bytes(d) <= 8 && !s.dst && size_of(local_type(x, f, d.a)) == bytes(a) &&
                atomicCAS(def + d.a, 0, i + 1) == 0)
                continue;
            atomicExch(def + d.a, ~0u);
        }
    }
    __syncthreads();
    for (U i = lane; i < f.count; i += blockDim.x) {
        auto &s = code[i];
        if (s.op == Address || s.op == Drop || s.op == Discriminant || s.op == Aggregate ||
            s.op == Invoke)
            continue;
        U operands = (s.op >= Add && s.op <= Ge) || s.op == Offset || s.op == CheckedAdd ||
                             s.op == CheckedMul
                         ? 2
                         : 1;
        for (U j = 0; j < operands; ++j) {
            auto &a = s.args[j];
            if (a.tag != 8 || a.b || a.c || !def[a.a] || def[a.a] == ~0u)
                continue;
            auto literal = code[def[a.a] - 1].args[0];
            if (bytes(a) == bytes(literal)) {
                a = literal;
                atomicAdd(&stats->copies, 1u);
            }
        }
        if (s.op == Switch && s.args[0].tag == 1) {
            auto val = bits(s.args[0]);
            for (U j = 0; j < s.width; j++) {
                auto t = x.p + s.other + 3 * j;
                if (val == (Wide(t[0]) | (Wide(t[1]) << 32)))
                    s.aux = t[2];
            }
            s.op = Goto;
            atomicAdd(&stats->branches, 1u);
        }
        if (s.op == Check && s.args[0].tag == 1 && bits(s.args[0]) == s.dst) {
            s.op = Goto;
            atomicAdd(&stats->proved, 1u);
        }
        if ((s.op == Div || s.op == Rem) && s.args[1].tag == 1) {
            Wide d = bits(s.args[1]);
            if (d && !(d & (d - 1))) {
                Wide value = s.op == Div ? __ffsll(d) - 1 : d - 1;
                s.op = s.op == Div ? Shr : And;
                s.args[1] = {1, U(value), U(value >> 32), 0, 8};
                atomicAdd(&stats->reductions, 1u);
            }
        }
    }
    __syncthreads();
    auto limit = [&](U i) { return i + 1 < f.nblocks ? x.block_map(f)[i + 1] : f.count; };
    for (;;) {
        bool progress = false;
        for (U i = lane; i < f.nblocks; i += blockDim.x) {
            if (atomicCAS(reached + i, 1, 2) != 1)
                continue;
            progress = true;
            auto &s = code[limit(i) - 1];
            if ((s.op == Check || s.op == Drop || s.op == Invoke) && s.args[1].d &&
                !(s.args[1].d >> 31))
                atomicCAS(reached + s.args[1].d - 1, 0, 1);
            if ((s.op == Goto || (s.op >= Switch && s.op <= Invoke) || intrinsic(s.op)) && s.aux != ~0u)
                atomicCAS(reached + s.aux, 0, 1);
            if (s.op == Switch)
                for (U j = 0; j < s.width; j++)
                    atomicCAS(reached + x.p[s.other + 3 * j + 2], 0, 1);
        }
        if (!__syncthreads_or(progress))
            break;
    }
    for (U i = lane; i < f.nblocks; i += blockDim.x) {
        if (!reached[i]) {
            for (U k = x.block_map(f)[i]; k < limit(i); k++)
                code[k].op = Dead;
            atomicAdd(&stats->unreachable, 1u);
        } else {
            auto &s = code[limit(i) - 1];
            if (s.op == Goto && s.aux == i + 1) {
                s.op = Dead;
                atomicAdd(&stats->fallthrough, 1u);
            }
        }
    }
    if (!lane) {
        atomicAdd(&stats->blocks, f.nblocks);
        atomicAdd(&stats->locals, f.locals);
    }
}

__global__ void simplify(Image x, U *words, Counts *stats) {
    simplify_block(blockIdx.x, x, words, stats);
}

// Select the most frequently referenced scalar locals for dedicated
// callee-saved registers. Address-taken and indirectly passed locals stay
// in memory. x8 is reserved for the indirect-result ABI.
__device__ void allocate(Image x, const Item &f, alloc::Registers &regs, bool enabled) {
    __shared__ U weight[1024];
    U lane = threadIdx.x;
    for (U j = lane; j < f.locals; j += blockDim.x) {
        regs.reg[j] = 0;
        weight[j] = scalar(size_of(local_type(x, f, j))) ? 0 : 0x80000000;
    }
    __syncthreads();
    auto touch = [&](Arg a, bool pin = false) {
        if (a.tag != 8 && a.tag != 9)
            return;
        if (a.tag == 8) {
            U width = size_of(local_type(x, f, a.a));
            // Only a full X-register home supports partial updates. Narrow
            // scalar homes must keep the upper bits zero for scalar_emit.
            bool field = native_quality && width == 8 && scalar(bytes(a)) &&
                         a.b <= 8 - bytes(a);
            if (pin || a.c || (!field && (a.b || bytes(a) != width))) {
                atomicOr(weight + a.a, 0x80000000);
                return;
            }
        }
        atomicAdd(weight + a.a, 1u);
    };
    for (U i = lane; i < f.argc; i += blockDim.x) {
        auto v = part(x, x.layouts(f)[f.locals + 1], i);
        // A single, full ABI component goes through put() in the prologue.
        touch(v.value, !native_quality || v.offset == Indirect || (v.offset & 0xf00) ||
                           (v.offset & 255) != bytes(v.value));
    }
    for (U pc = lane; pc < f.count; pc += blockDim.x) {
        auto &s = x.ins(f, pc);
        if (s.op == Dead)
            continue;
        touch(s.args[0], s.op == Address || s.op == Drop || s.op == Discriminant);
        if (s.op != Check && s.op != Invoke && s.op != Drop)
            touch(s.args[1]);
        bool checked = s.op == CheckedAdd || s.op == CheckedMul;
        auto d = s.args[2];
        bool packed = native_quality && bytes(d) == 8 && bytes(s.args[0]) == 4 &&
                      s.other == 4;
        touch(d, s.op == Aggregate || (checked && !packed) || s.op == Zero || s.op == Invoke);
        if (s.op == Aggregate || s.op == Invoke || s.op == Check || intrinsic(s.op)) {
            U at = s.op == Aggregate ? s.aux : intrinsic(s.op) ? s.other : s.args[1].tag;
            for (U j = 0; j < s.width; j++) {
                auto v = part(x, at, j);
                touch(v.value, v.offset == Indirect ||
                                   ((s.op == Check || s.op == Invoke) && (v.offset & 0xf00)));
            }
        }
    }
    __syncthreads();
    if (!lane) {
        U n = 0;
        while (enabled && n < 10) {
            U best = 0;
            for (U j = 1; j < f.locals; j++)
                if (!(weight[j] >> 31) && weight[j] >= ((x.policy & ssa::Registers) ? 2 : 3) && (!best || weight[j] > weight[best]))
                    best = j;
            if (!best)
                break;
            regs.reg[best] = 19 + n++;
            weight[best] = 0;
        }
        if (x.stats)
            for (U j=1;j<f.locals;++j)
                if (weight[j] && !(weight[j]>>31)) atomicAdd(&x.stats->spills,1u);
        regs.saved = (n + 1) / 2;
    }
    __syncthreads();
}

// Keep the GPU4 instruction primitives for scalar operations and stack
// probing. Address calculations only clobber x15..17. x0..7 hold payloads.
struct Lower : Selector {
    __device__ void branch(U bb) { out.emit(bb == ~0u ? 0xd4200000 : 0xfe000000 | bb); }
    __device__ void extend(U reg, U width) {
        if (width && width < 8)
            out.emit(0x93400000 | ((8 * width - 1) << 10) | (reg << 5) | reg);
    }
    __device__ void addr(Arg a) {
        if (a.tag == 3 || a.tag == 2) {
            symbol(wide_symbol(x, a.a), 15);
            if (a.b) {
                out.constant(16, a.b, 0);
                out.emit(0x8b1001ef);
            }
        } else
            address(a);
    }
    // AArch64 unsigned scaled displacement. Keep the existing address path
    // for dynamic indices, unaligned offsets and values beyond imm12.
    __device__ bool direct(bool load, Arg a, U reg, U n, U off) {
        if (!native_quality || (a.tag != 8 && a.tag != 9) || a.c || !scalar(n))
            return false;
        U shift = n == 8 ? 3 : n == 4 ? 2 : n == 2 ? 1 : 0;
        Wide delta = Wide(a.b) + off;
        if (a.tag == 8)
            delta += slots[a.a];
        if ((delta & (n - 1)) || (delta >> shift) >= 4096)
            return false;
        U base = 31; // sp
        if (a.tag == 9) {
            base = regs.reg[a.a];
            if (!base) {
                U slot = slots[a.a];
                if ((slot & 7) || slot >= 32768)
                    return false;
                out.emit(0xf94003ef | ((slot >> 3) << 10)); // ldr x15,[sp,#slot]
                base = 15;
            }
        }
        out.emit(0x39000000 | (shift << 30) | (U(load) << 22) |
                 (U(delta >> shift) << 10) | (base << 5) | reg);
        return true;
    }
    __device__ void get(Arg a, U reg, U n, U off = 0) {
        if (!n)
            return;
        if (a.tag == 1) {
            Wide v = off >= 8 ? 0 : bits(a) >> (off * 8);
            out.constant(reg, U(v), U(v >> 32));
            out.narrow(reg, n * 8);
        } else if (a.tag == 2) {
            if (off)
                out.constant(reg, a.c, 0);
            else {
                addr(a);
                out.move(reg, 15);
            }
        } else if (a.tag == 4) {
            U id = wide_symbol(x, a.a);
            out.emit(0xd53bd040 | reg); // mrs reg,tpidr_el0
            out.relocate(id, R_AARCH64_TLSLE_ADD_TPREL_HI12);
            out.emit(0x91400000 | reg << 5 | reg);
            out.relocate(id, R_AARCH64_TLSLE_ADD_TPREL_LO12_NC);
            out.emit(0x91000000 | reg << 5 | reg);
        } else if (a.tag == 8 && regs.reg[a.a]) {
            U src = regs.reg[a.a];
            if (native_quality && n < 8 && size_of(local_type(x, f, a.a)) == 8) {
                U bit = (a.b + off) * 8;
                out.emit(0xd3400000 | (bit << 16) | ((bit + n * 8 - 1) << 10) |
                         (src << 5) | reg); // ubfx
            } else
                out.move(reg, src);
        } else if (!direct(true, a, reg, n, off)) {
            addr(a);
            access(true, reg, 15, n, off);
        }
    }
    __device__ void put(Arg d, U reg, U n, U off = 0) {
        if (!n)
            return;
        if (d.tag == 8 && regs.reg[d.a]) {
            U dst = regs.reg[d.a];
            if (native_quality && n < 8 && size_of(local_type(x, f, d.a)) == 8) {
                U rotate = (64 - (d.b + off) * 8) & 63;
                out.emit(0xb3400000 | (rotate << 16) | ((n * 8 - 1) << 10) |
                         (reg << 5) | dst); // bfi preserves adjacent fields
            } else {
                out.narrow(reg, n * 8);
                out.move(dst, reg);
            }
        } else if (!direct(false, d, reg, n, off)) {
            addr(d);
            access(false, reg, 15, n, off);
        }
    }
    __device__ static U chunk(U n) { return n >= 8 ? 8 : n >= 4 ? 4 : n >= 2 ? 2 : 1; }
    __device__ void copy_mem(U to, U from, U n) {
        // LDUR/STUR have signed 9-bit displacements. Large copies
        // (including x8 indirect results) must use address updates.
        if (n > 128) {
            out.move(9, from);
            out.move(10, to);
            out.constant(11, n, 0);
            transfer_bytes(false);
            return;
        }
        for (U j = 0; j < n;) {
#ifdef GPU7_HOT
            if (n - j >= 16) {
                hot::pair(out, to, from, j);
                j += 16;
                continue;
            }
#endif
            U w = chunk(n - j);
            access(true, 12, from, w, j);
            access(false, 12, to, w, j);
            j += w;
        }
    }
    // x9 source, x10 destination (byte value for fill), x11 length.
    __device__ void transfer_bytes(bool fill) {
        U empty = out.n;
        out.emit(0);
        if (fill) {
            out.emit(0x3800152a); // strb w10,[x9],#1
            out.emit(0xf100056b); // subs x11,x11,#1
            out.emit(0x54ffffc1); // b.ne -8
        } else {
            out.emit(0xeb09015f); // cmp x10,x9
            out.emit(0x54000109); // b.ls forward
            out.emit(0x8b0b0129); // add x9,x9,x11
            out.emit(0x8b0b014a); // add x10,x10,x11
            out.emit(0x385ffd2c); // ldrb w12,[x9,#-1]!
            out.emit(0x381ffd4c); // strb w12,[x10,#-1]!
            out.emit(0xf100056b);
            out.emit(0x54ffffa1); // b.ne -12
            out.emit(0x14000005); // b done
            out.emit(0x3840152c); // ldrb w12,[x9],#1
            out.emit(0x3800154c); // strb w12,[x10],#1
            out.emit(0xf100056b);
            out.emit(0x54ffffa1);
        }
        out.patch(empty, 0xb400000b | ((out.n - empty) << 5));
    }
    __device__ void copy(Arg d, Arg a, bool sign) {
        U n = bytes(d);
        if (!n)
            return;
#ifdef GPU_GRAPH_CODEGEN
        // Rust slice pairs and small iterator values often move between two
        // subfields of larger stack slots. Take the whole snapshot before
        // publishing any field, even when the projections overlap.
        if ((n == 16 || n == 32) && a.tag == 8 && d.tag == 8 && !a.c && !d.c &&
            !regs.reg[a.a] && !regs.reg[d.a] && bytes(a) == n) {
            Wide from = Wide(slots[a.a]) + a.b, to = Wide(slots[d.a]) + d.b;
            if (from == to) return;
            if (!((from | to) & 7) && max(from, to) + n <= 520) {
                for (U j = 0; j < n; j += 16) {
                    U r = 9 + j / 8;
                    out.emit(0xa94003e0 | (U((from + j) / 8) << 15) | ((r + 1) << 10) | r);
                }
                for (U j = 0; j < n; j += 16) {
                    U r = 9 + j / 8;
                    out.emit(0xa90003e0 | (U((to + j) / 8) << 15) | ((r + 1) << 10) | r);
                }
                return;
            }
        }
#endif
        if (scalar(n)) {
            U w = min(n, bytes(a));
            // LDR[B/H] and LDR W already zero-extend a full destination.
            if (native_quality && w == n && d.tag == 8 && regs.reg[d.a] &&
                n == size_of(local_type(x, f, d.a)) && (a.tag != 8 || !regs.reg[a.a]) &&
                direct(true, a, regs.reg[d.a], n, 0))
                return;
            get(a, 9, w);
            if (sign && n > w)
                extend(9, w);
            put(d, 9, n);
            return;
        }
        if (a.tag == 2 && n == 16) {
            get(a, 9, 8);
            put(d, 9, 8);
            get(a, 9, 8, 8);
            put(d, 9, 8, 8);
            return;
        }
        if (a.tag == 1) {
            get(a, 9, 8);
            for (U j = 0; j < n;) {
                U w = chunk(n - j);
                put(d, 9, w, j);
                j += w;
                if (j < n)
                    out.emit(0xd340fd29 | ((w * 8) << 16)); // lsr
            }
            return;
        }
        addr(a);
        out.move(13, 15);
        addr(d);
        if (n == 16) {
            // Scalar pairs can partially overlap. Snapshot both limbs.
#ifdef GPU7_HOT
            hot::pair(out, 15, 13, 0);
#else
            access(true, 11, 13, 8);
            access(true, 12, 13, 8, 8);
            access(false, 11, 15, 8);
            access(false, 12, 15, 8, 8);
#endif
        } else {
            copy_mem(15, 13, n);
        }
    }
    __device__ void transfer(Arg a, U abi, U &r, bool load, U &scratch, U &v, U caller) {
        if (!abi)
            return;
        if (abi == 0x20008) {
            // AAPCS64 allocates SIMD registers independently of GPRs.
            if (load) {
                get(a, 9, 8);
                out.emit(0x9e670120 | v); // fmov dN,x9
            } else {
                out.emit(0x9e660009 | (v << 5)); // fmov x9,dN
                put(a, 9, 8);
            }
            ++v;
            return;
        }
        if (abi == Indirect) {
            addr(a);
            if (load) {
                out.move(13, 15);
                out.emit(0x910003e0 | (scratch << 10) | r);
                copy_mem(r, 13, bytes(a));
                scratch = align_up(scratch + bytes(a), 16);
            } else
                copy_mem(15, r, bytes(a));
            r++;
            return;
        }
        auto component = [&](U n, U off) {
            if (r >= 8) {
                // Outgoing stack arguments occupy [sp,sp+16). The incoming
                // area is above the frame and saved register pairs.
                if (load) {
                    get(a, 9, n, off);
                    access(false, 9, 31, n, 8 * (r - 8));
                } else {
                    out.constant(10, caller, 0);
                    out.emit(0x8b2a63ea); // add x10,sp,x10,UXTX
                    access(true, 9, 10, n, 8 * (r - 8));
                    if (abi == 0x10001 || (off && (abi & 0x40000)))
                        out.narrow(9, 1);
                    put(a, 9, n, off);
                }
            } else if (load)
                get(a, r, n, off);
            else {
                if (abi == 0x10001 || (off && (abi & 0x40000)))
                    out.narrow(r, 1);
                put(a, r, n, off);
            }
            ++r;
        };
        component(abi & 255, 0);
        if ((abi >> 8) & 15)
            component((abi >> 8) & 15, (abi >> 12) & 15);
    }
    __device__ void arguments(U at, U count, bool load, U caller = 0) {
        U r = 0, scratch = 48, v = 0;
        for (U i = 0; i < count; i++) {
            auto &a = part(x, at, i);
            transfer(a.value, a.offset, r, load, scratch, v, caller);
        }
    }
    __device__ void result(Arg d, U abi, bool outgoing) {
        if (abi == Indirect) {
            if (outgoing) {
                access(true, 13, 31, 8, 32);
                addr(d);
                copy_mem(13, 15, bytes(d));
            } else {
                addr(d);
                out.move(8, 15);
            }
        } else {
            U r = 0, v = 0, unused = 0;
            transfer(d, abi, r, outgoing, unused, v, 0);
        }
    }
    __device__ void aggregate(const Ins &s, Arg dst) {
        // Evaluate all fields before modifying potentially aliased storage.
        bool small = native_quality && s.width <= 4;
        for (U i = 0; small && i < s.width; i++)
            small = scalar(bytes(part(x, s.aux, i).value));
        U scratch = 0;
        for (U i = 0; i < s.width; i++) {
            auto a = part(x, s.aux, i).value;
            for (U j = 0; j < bytes(a);) {
                U n = chunk(bytes(a) - j);
                get(a, small ? 9 + i : 9, n, j);
                if (!small)
                    access(false, 9, 31, n, 48 + scratch);
                j += n;
                scratch += n;
            }
        }
        addr(dst);
        scratch = 0;
        for (U i = 0; i < s.width; i++) {
            auto &v = part(x, s.aux, i);
            for (U j = 0; j < bytes(v.value);) {
                U n = chunk(bytes(v.value) - j);
                if (!small)
                    access(true, 9, 31, n, 48 + scratch);
                access(false, small ? 9 + i : 9, 15, n, v.offset + j);
                j += n;
                scratch += n;
            }
        }
        if (s.other) {
            auto t = x.p + s.other;
            if (!t[0] || (t[0] == 2 && s.dst == t[7]))
                return;
            Wide value =
                t[0] == 1 ? bits(s.args[1]) : (Wide(t[3]) | (Wide(t[4]) << 32)) + s.dst - t[5];
            out.constant(9, U(value), U(value >> 32));
            access(false, 9, 15, t[2], t[1]);
        }
    }
    __device__ void discriminant(const U *t, Arg a) {
        if (!t[0]) {
            out.constant(9, t[3], t[4]);
            return;
        }
        get(a, 9, t[2], t[1]);
        if (t[0] == 1) {
            if (t[5])
                extend(9, t[2]);
            return;
        }
        out.constant(10, t[3], t[4]);
        out.emit(0xcb0a0129); // sub
        out.narrow(9, t[2] * 8);
        out.constant(10, t[6] - t[5], 0);
        out.emit(0xeb0a013f);
        out.constant(11, t[5], 0);
        out.emit(0x8b0b0129);
        out.constant(10, t[7], 0);
        out.emit(0x9a8a9129); // csel x9,x9,x10,ls
    }
    __device__ void inline_call(const Ins &s) {
        if (s.op == SliceSize) {
            get(part(x, s.other, 0).value, 9, 8, 8);
            out.constant(10, s.dst, 0);
            out.emit(0x9b0a7d29); // mul x9,x9,x10
            put(s.args[2], 9, 8);
            branch(s.aux);
            return;
        }
        if (s.op == SaturatingSub) {
            get(part(x, s.other, 0).value, 9, 8);
            get(part(x, s.other, 1).value, 10, 8);
            out.emit(0xeb0a0129); // subs x9,x9,x10
            out.emit(0x9a9f2129); // csel x9,x9,xzr,hs
            put(s.args[2], 9, 8);
            branch(s.aux);
            return;
        }
        for (U i = 0; i < s.width; i++) {
            Arg a = part(x, s.other, i).value;
            get(a, 9 + i, bytes(a));
        }
        if (s.op == ArithmeticOffset) {
            out.constant(11, s.dst, 0);
            out.emit(0x9b0b2549); // madd x9,x10,x11,x9
        }
        if (s.op == Popcount) {
            out.emit(0x9e670120); // fmov d0,x9
            out.emit(0x0e205800); // cnt v0.8b,v0.8b
            out.emit(0x0e31b800); // addv b0,v0.8b
            out.emit(0x0e013c09); // umov w9,v0.b[0]
        }
        if (s.op == LeadingZeros || s.op == TrailingZeros) {
            U wide = bytes(part(x, s.other, 0).value) == 8 ? 0x80000000 : 0;
            if (s.op == TrailingZeros)
                out.emit(0x5ac00129 | wide); // rbit
            out.emit(0x5ac01129 | wide); // clz
        }
        if (s.op == FunnelLeft) {
            out.emit(0x9acb2129); // lsl x9,x9,x11
            out.emit(0xcb0b03eb); // neg x11,x11
            out.emit(0x9acb254a); // lsr x10,x10,x11
            out.emit(0xf100017f);
            out.emit(0x9a9f114a); // zero second term at shift zero
            out.emit(0xaa0a0129);
        }
        // A sole 64-bit lane already occupies x9 for ExtractLane.
        if (s.op == OrBytes)
            out.emit(0xaa0a0129);
        if (s.op == SplatByte) {
            out.emit(0x0e010d20); // dup v0.8b,w9
            out.emit(0x9e660009);
        }
        if (s.op == EqualBytes || s.op == SignedGeBytes || s.op == SignedLtBytes) {
            out.emit(0x9e670120);
            out.emit(0x9e670141);
            out.emit(s.op == EqualBytes ? 0x2e218c00 :
                     s.op == SignedGeBytes ? 0x0e213c00 : 0x0e203420); // cmeq, cmge, reversed cmgt
            out.emit(0x9e660009);
        }
        if (s.op == Distance) {
            out.emit(0xcb0a0129);
            if (s.dst > 1) {
                out.constant(10, s.dst, 0);
                out.emit(0x9aca0929);
            }
        }
        if (s.op == ExactDiv)
            out.emit(0x9aca0929);
        if (s.op == SaturatingAdd) {
            out.emit(0xab0a0129); // adds x9,x9,x10
            out.emit(0xda9f3129); // csinv x9,x9,xzr,lo
        }
        if (s.op == Minimum) {
            out.emit(0xeb0a013f);
            out.emit(s.dst ? 0x9a8a2129 : 0x9a8a9129); // csel hs or ls
        }
        if (s.op == FillBytes || s.op == MoveBytes) {
            // x11 is a count of T. Copy backwards when dst is above src
            // so that overlapping moves observe the original bytes.
            out.constant(12, s.dst, 0);
            out.emit(0x9b0c7d6b); // mul x11,x11,x12
            transfer_bytes(s.op == FillBytes);
            if (s.aux != ~0u)
                branch(s.aux);
            return;
        }
        if (s.op == CompareBytes) {
            out.move(12, 9);
            out.constant(9, 0, 0);
            out.emit(0xb40000cb); // cbz x11,end
            out.emit(0x38401589); // ldrb w9,[x12],#1
            out.emit(0x3840154d); // ldrb w13,[x10],#1
            out.emit(0xf100056b); // subs x11,x11,#1
            out.emit(0xeb0d0129); // subs x9,x9,x13
            out.emit(0x54ffff60); // b.eq loop
        }
        put(s.args[2], 9, bytes(s.args[2]));
        branch(s.aux);
    }

    // Exception data registers are volatile. Save the unwind object before
    // entering the first cleanup, outside the indirect return and scratch area.
    __device__ void landing(const Ins &s) {
        U target = s.args[1].d;
        if (!target)
            return;
        if (target >> 31) {
            call(wide_symbol(x, target == ~0u ? x.runtime(2) : target & 0x7fffffff));
            out.emit(0xd4200000);
        } else {
            access(false, 0, 31, 8, 40);
            branch(target - 1);
        }
    }

    __device__ void lower(U pc, U frame) {
        auto &s = x.ins(f, pc);
        Arg a = s.args[0], b = s.args[1], d = s.args[2];
        U n = bytes(d);
        U ret = x.layouts(f)[f.locals];
        out.n = out.nr = 0;
        if (!pc) {
            out.save(regs.saved);
            adjust(frame, true);
            out.emit(0xa9017bfd);
            out.emit(0x910043fd); // add x29,sp,#16 (saved FP/LR)
            if (ret == Indirect)
                access(false, 8, 31, 8, 32);
            arguments(x.layouts(f)[f.locals + 1], f.argc, false, frame + 16 * regs.saved);
        }
        out.entry = out.n;
        if (scalar_emit(*this,s,true)) return;
        switch (s.op) {
        case Dead:
            return;
        case Unreachable:
            out.emit(0xd4200000);
            return;
        case Goto:
            branch(s.aux);
            return;
        case Return:
            result({8, 0, 0, 0, size_of(local_type(x, f, 0))}, ret, true);
            out.emit(0xa9417bfd);
            adjust(frame, false);
            out.restore(regs.saved);
            out.emit(0xd65f03c0);
            return;
        case Entry:
            out.move(2, 1);
            out.emit(0x93407c01); // sxtw x1,w0
            symbol(wide_symbol(x, s.width), 0);
            out.constant(3, s.dst, 0);
            call(wide_symbol(x, s.other));
            return; // the following Return preserves w0
        case Forward:
            if (s.other != ~0u)
                call(wide_symbol(x, s.other));
            return;
        case Resume:
            access(true, 0, 31, 8, 40);
            call(wide_symbol(x, s.other));
            out.emit(0xd4200000);
            return;
        case Subslice:
            get(a, 9, 8);
            get(a, 10, 8, 8);
            out.constant(11, s.dst, 0);
            out.emit(0x8b0b0129); // add x9,x9,x11
            out.constant(11, s.width, 0);
            out.emit(0xcb0b014a); // sub x10,x10,x11
            put(d, 9, 8);
            put(d, 10, 8, 8);
            return;
        case Invoke:
            arguments(b.tag, s.width, true);
            if (s.dst == Indirect)
                result(d, s.dst, false);
            if (s.other == ~0u) {
                if (b.a) {
                    get(a, 14, 8, 8);
                    out.emit(0xf94001ce | (b.a << 10)); // ldr x14,[x14,#slot*8]
                } else
                    get(a, 14, 8);
                out.emit(0xd63f01c0); // blr x14
            } else
                call(wide_symbol(x, s.other));
            if (s.dst != Indirect)
                result(d, s.dst, false);
            branch(s.aux);
            landing(s);
            return;
        case Check: {
            get(a, 9, 1);
            U at = out.n;
            out.emit(0);
            arguments(b.tag, s.width, true);
            call(wide_symbol(x, s.other));
            out.emit(0xd4200000);
            out.patch(at, (s.dst ? 0xb5000009 : 0xb4000009) | ((out.n - at) << 5));
            branch(s.aux);
            landing(s);
            return;
        }
        case Drop:
            addr(a);
            out.move(0, 15);
            call(wide_symbol(x, s.other));
            branch(s.aux);
            landing(s);
            return;
        case Switch:
            get(a, 9, bytes(a));
#ifdef GPU7_HOT
            if (hot::select_switch(x, f, s, pc, out))
                return;
#endif
            for (U j = 0; j < s.width; j++) {
                auto t = x.p + s.other + 3 * j;
                out.constant(10, t[0], t[1]);
                out.emit(0xeb0a013f);
                out.emit(0x54000041);
                branch(t[2]);
            }
            branch(s.aux);
            return;
        case ArithmeticOffset:
        case Popcount:
        case LeadingZeros:
        case TrailingZeros:
        case FunnelLeft:
        case ExtractLane:
        case SplatByte:
        case EqualBytes:
        case OrBytes:
        case SignedGeBytes:
        case SignedLtBytes:
        case SaturatingSub:
        case SliceSize:
        case SaturatingAdd:
        case MoveBytes:
        case FillBytes:
        case Distance:
        case ExactDiv:
        case Minimum:
        case CompareBytes:
            inline_call(s);
            return;
        case Copy:
            copy(d, a, s.dst);
            return;
        case Aggregate:
            aggregate(s, d);
            return;
        case Zero:
            addr(d);
            for (U j = 0; j < n;) {
                U w = chunk(n - j);
                access(false, 31, 15, w, j);
                j += w;
            }
            return;
        case Discriminant:
            discriminant(x.p + s.aux, a);
            break;
        case Metadata:
            get(a, 9, 8, 8);
            break;
        case Address:
            addr(a);
            out.move(9, 15);
            if (s.dst) {
                get({8, a.a, 0, 0, 16}, 10, 8, 8);
                put(d, 10, 8, 8);
                n = 8;
            }
            break;
        case Unsize:
            get(a, 9, 8);
            get(b, 10, 8);
            put(d, 10, 8, 8);
            n = 8;
            break;
        case Not:
            get(a, 9, n);
            out.emit(0xaa2903e9);
            if (s.dst)
                out.narrow(9, 1);
            break;
        case Offset:
            get(a, 9, 8);
            get(b, 10, 8);
            out.constant(11, s.aux, 0);
            out.emit(0x9b0b2549);
            break;
        case CheckedMul:
            get(a, 9, bytes(a));
            get(b, 10, bytes(b));
            out.emit(0x9b0a7d2b); // mul x11,x9,x10
            if (s.aux == 64)
                out.emit(0x9bca7d29); // umulh x9,x9,x10
            else
                out.emit(0xd340fd69 | (s.aux << 16)); // lsr x9,x11,#width
            out.emit(0xf100013f);
            out.emit(0x9a9f07e9); // cset ne
            put(d, 11, bytes(a));
            put(d, 9, 1, s.other);
            return;
        case CheckedAdd:
            get(a, 9, bytes(a));
            get(b, 10, bytes(b));
            out.emit(0x8b0a012b);
            out.narrow(11, s.aux);
            out.emit(0xeb09017f);
            out.emit(0x9a9f27e9); // cset lo
            put(d, 11, bytes(a));
            put(d, 9, 1, s.other);
            return;
        default:
            get(a, 9, bytes(a));
            get(b, 10, bytes(b));
            if (s.dst && s.op == Shr) {
                extend(9, bytes(a));
                out.narrow(10, bytes(a) == 8 ? 6 : bytes(a) == 4 ? 5 : bytes(a) == 2 ? 4 : 3);
                out.emit(0x9aca2929);
            } else if (s.dst && s.op >= Lt && s.op <= Ge) {
                extend(9, bytes(a));
                extend(10, bytes(b));
                out.emit(0xeb0a013f);
                const U inverse[] = {10, 12, 13, 11};
                out.emit(0x9a9f07e9 | (inverse[s.op - Lt] << 12));
            } else
                out.arithmetic(s);
        }
        put(d, 9, n);
    }
};

__device__ void lower_wide_block(U id, Image x, MemoryFragment *code, SectionPiece *layout, bool enabled) {
    if (x.rejected() || id >= x.h().items)
        return;
    const Item &f = x.item(id);
    if (f.kind != 1)
        return;
    __shared__ alloc::Registers regs;
    __shared__ U slots[1024], frame;
    allocate(x, f, regs, enabled);
    if (!threadIdx.x) {
        U scratch = 0;
        for (U i = 0; i < f.count; i++) {
            auto &s = x.ins(f, i);
            if (s.op != Aggregate && s.op != Invoke)
                continue;
            U total = 0;
            for (U j = 0; j < s.width; j++) {
                auto &v = part(x, s.op == Aggregate ? s.aux : s.args[1].tag, j);
                if (s.op == Aggregate)
                    total += bytes(v.value);
                else if (v.offset == Indirect)
                    total += align_up(bytes(v.value), 16);
            }
            scratch = max(total, scratch);
        }
        U cursor = 48 + scratch;
        for (U j = 0; j < f.locals; j++) {
            if (regs.reg[j] && (x.policy & ssa::Registers)) continue;
            U t = local_type(x, f, j);
            cursor = align_up(cursor, alignment_of(t));
            slots[j] = cursor;
            cursor += size_of(t);
        }
        frame = align_up(cursor, 16);
        if (x.stats) {
            atomicAdd(&x.stats->frame,frame);
            atomicMax(&x.stats->largest,frame);
        }
    }
    __syncthreads();
    auto fragments = code + f.first;
    for (U pc = threadIdx.x; pc < f.count; pc += blockDim.x)
        Lower{{x, f, slots, fragments[pc], regs}}.lower(pc, frame);
    finish_offsets(x, id, f, fragments, layout);
    if (!threadIdx.x) {
        auto &s = layout[id];
        s.frame = frame;
        s.saved = regs.saved;
        s.fde_size = cfi::record(nullptr, x, f, s, fragments);
        if (x.unwind() && !s.size)
            s.lsda_size = 0;
        else if (x.unwind())
            s.lsda_size = cfi::lsda(nullptr, x, f, fragments);
    }
}

__global__ void lower_wide(Image x, MemoryFragment *code, SectionPiece *layout, bool enabled) {
    lower_wide_block(blockIdx.x, x, code, layout, enabled);
}
} // namespace wide
