#pragma once
#include "image.hpp"
#include "../whole-regalloc/allocate.hpp"
#include <elf.h>

// Each lane selects a single MIR operation into a bounded fragment. Offsets
// and branch destinations become known after a function-local prefix scan.
struct Fix {
    U at, symbol, kind;
};
template <U Words, U Relocs> struct BasicFragment {
    U words[Words], n, offset, nr, reloc_offset, entry;
    Fix relocs[Relocs];
    // Count the exact expansion even on overflow. A CUDA trap would
    // destroy the shared compiler context and unrelated requests.
    __device__ void patch(U at, U word) {
        if (at < Words)
            words[at] = word;
    }
    __device__ void emit(U x) { patch(n++, x); }
    __device__ void relocate(U symbol, U kind) {
        if (nr < Relocs)
            relocs[nr] = {n, symbol + 1, kind};
        ++nr;
    }
    __device__ bool overflowed() const { return n > Words || nr > Relocs; }
    __device__ void constant(U reg, U lo, U hi) {
        Wide bits = lo | (Wide(hi) << 32);
        emit(0xd2800000 | ((lo & 65535) << 5) | reg);
        for (U i = 1; i < 4; i++) {
            U piece = (bits >> (16 * i)) & 65535;
            if (piece)
                emit(0xf2800000 | (i << 21) | (piece << 5) | reg);
        }
    }
    // Local zero is the return place. Each local has space for both limbs.
    __device__ static U slot(U l) { return 2 * (l + 1); }
    __device__ void move(U dst, U src) { emit(0xaa0003e0 | (src << 16) | dst); }
    // AAPCS64 nonvolatile register pairs. The frame pointer still points at
    // the saved fp/lr. Push x19..x28 before allocating the fixed local frame.
    __device__ void save(U count) {
        for (U i = 0; i < count; ++i)
            emit(0xa9bf03e0 | ((20 + 2 * i) << 10) | (19 + 2 * i)); // stp [sp,#-16]!
    }
    __device__ void restore(U count) {
        while (count) {
            U i = --count;
            emit(0xa8c103e0 | ((20 + 2 * i) << 10) | (19 + 2 * i)); // ldp [sp],#16
        }
    }
    __device__ void load(const alloc::Registers &regs, U reg, U offset) {
        U phys = regs.reg[offset / 2 - 1];
        if (phys)
            move(reg, phys + (offset & 1));
        else
            emit(0xf94003e0 | (offset << 10) | reg);
    }
    __device__ void store(const alloc::Registers &regs, U reg, U offset) {
        U phys = regs.reg[offset / 2 - 1];
        if (phys)
            move(phys + (offset & 1), reg);
        else
            emit(0xf90003e0 | (offset << 10) | reg);
    }
    __device__ void narrow(U reg, U bits) {
        if (bits < 64)
            emit(0xd3400000 | ((bits - 1) << 10) | (reg << 5) | reg);
    }
    __device__ void operand(const alloc::Registers &regs, Image x, const Item &d, const Arg &a,
                            U reg, bool wide = false) {
        switch (a.tag) {
        case 0:
            load(regs, reg, slot(a.a));
            if (wide) {
                if (x.p[d.types + a.a] == 128)
                    load(regs, reg + 2, slot(a.a) + 1);
                else
                    constant(reg + 2, 0, 0);
            }
            break;
        case 1:
            constant(reg, a.a, a.b);
            if (wide)
                constant(reg + 2, a.c, a.d);
            break;
        case 2:
            relocate(a.a, R_AARCH64_ADR_PREL_PG_HI21);
            emit(0x90000000 | reg);
            relocate(a.a, R_AARCH64_ADD_ABS_LO12_NC);
            emit(0x91000000 | (reg << 5) | reg);
            if (wide)
                constant(reg + 2, a.b, 0); // direct static array unsized to a byte slice
            break;
        case 3: // dereference byte
            load(regs, reg, slot(a.a));
            emit(0x39400000 | (reg << 5) | reg);
            if (wide)
                constant(reg + 2, 0, 0);
            break;
        case 6: // Slice metadata
            load(regs, reg, slot(a.a) + 1);
            break;
        case 7: // &[u8; N] -> &[u8]
            load(regs, reg, slot(a.a));
            constant(reg + 2, a.b, 0);
            break;
        case 4:
        case 5: // Address of byte at dynamic or constant index
            load(regs, reg, slot(a.a));
            if (a.tag == 4)
                load(regs, 14, slot(a.b));
            else
                constant(14, a.b, 0);
            emit(0x8b0e0000 | (reg << 5) | reg);
            break;
        }
    }
    __device__ void arithmetic(const Ins &s) {
        // x9,x10 low limbs. x11,x12 high limbs for i128.
        bool wide = s.aux == 128;
        switch (s.op) {
        case Copy:
            break;
        case Add:
            emit(0x8b0a0129);
            break;
        case Sub:
            emit(0xcb0a0129);
            break;
        case Mul:
            emit(0x9b0a7d29);
            break;
        case Div:
            emit(0x9aca0929);
            break;
        case Rem:
            emit(0x9aca092d);
            emit(0x9b0aa5a9);
            break; // msub x9,x13,x10,x9
        case And:
        case Or:
        case Xor: {
            U op = s.op == And ? 0x8a000000 : s.op == Or ? 0xaa000000 : 0xca000000;
            emit(op | 0x000a0129);
            if (wide)
                emit(op | 0x000c016b);
            break;
        }
        case Shl:
        case Shr:
            if (wide) {
                // Carry from x9 to x11. Splitting the shift also handles zero.
                emit(0xd341fd2d);              // lsr x13,x9,#1
                emit(0xaa2a03ee);              // mvn x14,x10
                emit(0x9ace25ad);              // lsrv x13,x13,x14
                emit(0x9aca216b);              // lslv x11,x11,x10
                emit(0xaa0d016b);              // orr x11,x11,x13
                emit(0x9aca2129);              // lslv x9,x9,x10
                emit(0xf27a015f);              // tst x10,#64
                emit(0x9a8b112b);              // csel x11,x9,x11,ne
                emit(0x9a8903e9 | (1u << 12)); // csel x9,xzr,x9,ne
            } else {
                if (s.aux < 64)
                    narrow(10, __ffs(s.aux) - 1);
                emit(s.op == Shl ? 0x9aca2129 : 0x9aca2529);
            }
            break;
        case Eq:
        case Ne:
        case Lt:
        case Le:
        case Gt:
        case Ge: {
            if (wide) {
                emit(0xca0a0129);
                emit(0xca0c016b);
                emit(0xaa0b0129); // differing bits
                emit(0xf100013f); // cmp x9,0
            } else
                emit(0xeb0a013f);
            const U inverse[] = {1, 0, 2, 8, 9, 3};
            emit(0x9a9f07e9 | (inverse[s.op - Eq] << 12)); // cset
            break;
        }
        }
    }

    __device__ void select(const alloc::Registers &regs, Image x, const Item &d, U pc) {
        const Ins &s = x.ins(d, pc);
        n = nr = 0;
        U frame = 16 * (d.locals + 1);
        if (!pc) {
            save(regs.saved);
            emit(0xd10003ff | (frame << 10)); // sub sp,sp,frame
            emit(0xa9007bfd);                 // stp x29,x30,[sp]
            emit(0x910003fd);                 // mov x29,sp
            for (U i = 0; i < d.argc; i++) {
                narrow(i, x.p[d.types + i + 1]);
                store(regs, i, slot(i + 1));
            }
        }
        entry = n;
        if (s.op == Dead)
            return;
        if (s.op == Unreachable || s.op == Assert) {
            emit(0xd4200000); // brk; a reachable, unproved assert rejects the object
            return;
        }
        if (s.op < Return) {
            operand(regs, x, d, s.args[0], 9, s.width == 128 || s.aux == 128);
            if (s.op != Copy)
                operand(regs, x, d, s.args[1], 10, s.aux == 128);
            arithmetic(s);
            narrow(9, s.width);
            store(regs, 9, slot(s.dst));
            if (s.width == 128)
                store(regs, 11, slot(s.dst) + 1);
        } else if (s.op == Return) {
            load(regs, 0, slot(0));
            emit(0xa9407bfd);
            emit(0x910003ff | (frame << 10));
            restore(regs.saved);
            emit(0xd65f03c0);
        } else {
            if (s.op == Branch) {
                operand(regs, x, d, s.args[0], 9);
                operand(regs, x, d, s.args[1], 10);
                emit(0xeb0a013f);
                emit(0x54000041); // b.ne +8
                emit(s.aux);
            } else if (s.op == Call) {
                for (U i = 0; i < s.width; i++)
                    operand(regs, x, d, s.args[i], i);
                relocate(s.other, R_AARCH64_CALL26);
                emit(0x94000000);
                narrow(0, x.p[d.types + s.dst]);
                store(regs, 0, slot(s.dst));
            }
            emit(s.op == Branch ? s.other : s.aux);
        }
    }
};

using Fragment = BasicFragment<48, 6>;
struct SectionPiece {
    U offset, size, reloc, count, name;
    U frame, saved, fde, fde_size, fde_reloc, lsda, lsda_size;
};
template <class F>
__device__ void finish_offsets(Image x, U id, const Item &d, F *f, SectionPiece *layout) {
    __syncthreads();
    if (!threadIdx.x) {
        U offset = 0, rels = 0;
        bool overflow = false;
        for (U pc = 0; pc < d.count; pc++) {
            overflow |= f[pc].overflowed();
            f[pc].offset = offset;
            offset += f[pc].n;
            f[pc].reloc_offset = rels;
            rels += f[pc].nr;
        }
        // The next kernel skips layout and publication on any overflow.
        if (overflow)
            atomicExch(x.fragment_overflow, 1u);
        layout[id].size = offset * 4;
        layout[id].count = rels;
    }
}

__global__ void lower(Image x, Fragment *code, SectionPiece *layout, alloc::Block *space) {
    U id = blockIdx.x;
    auto &d = x.item(id);
    if (d.kind != 1)
        return;
    __shared__ alloc::Registers regs;
    alloc::allocate(x, d, space, regs, false);
    auto *f = code + d.first;
    for (U pc = threadIdx.x; pc < d.count; pc += blockDim.x)
        f[pc].select(regs, x, d, pc);
    finish_offsets(x, id, d, f, layout);
}
