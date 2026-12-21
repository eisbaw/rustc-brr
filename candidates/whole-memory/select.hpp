#pragma once
#include "../whole-backend/select.hpp"
#include "../typed-mir/unwind.hpp"
#include "../device-ssa/scalar.hpp"

using MemoryFragment = BasicFragment<192, 16>;

// One lane emits a full MIR operation. x0..x7 stage values (all sources
// before any writes), x9..x14 arithmetic, x15..x17 address temporaries.
struct Selector {
    Image x;
    const Item &f;
    const U *slots;
    MemoryFragment &out;
    const alloc::Registers &regs;

    __device__ void access(bool read, U reg, U base, U width, U offset = 0) {
        // LDUR/STUR variants take byte offsets, including unaligned fields.
        U scale = width == 8 ? 3 : width == 4 ? 2 : width == 2 ? 1 : 0;
        out.emit(0x38000000 | (scale << 30) | (U(read) << 22) | (offset << 12) | (base << 5) | reg);
    }
    __device__ void local(U id, U reg) {
        U offset = slots[id];
        out.emit(0x910003e0 | ((offset & 4095) << 10) | reg); // add reg,sp,#low
        if (offset >= 4096)
            out.emit(0x91400000 | ((offset >> 12) << 10) | (reg << 5) | reg);
    }
    __device__ void adjust(U frame, bool push) {
        // Keep in sync with cfi::Frame::adjust. Touch each 4 KiB page
        // before descending further. The final STP touches the last page.
        if (push) {
            for (U i = 0; i < frame / 4096; ++i) {
                out.emit(0xd14007ff); // sub sp,sp,#1,lsl #12
                out.emit(0xf90003ff); // str xzr,[sp]
            }
            out.emit(0xd10003ff | ((frame & 4095) << 10));
        } else {
            out.emit(0x910003ff | ((frame & 4095) << 10));
            if (frame >= 4096)
                out.emit(0x914003ff | ((frame >> 12) << 10));
        }
    }
    __device__ void symbol(U id, U reg) {
        out.relocate(id, R_AARCH64_ADR_PREL_PG_HI21);
        out.emit(0x90000000 | reg);
        out.relocate(id, R_AARCH64_ADD_ABS_LO12_NC);
        out.emit(0x91000000 | (reg << 5) | reg);
    }
    __device__ void address(const Arg &p) {
        if (p.tag == 9 && regs.reg[p.a])
            out.move(15, regs.reg[p.a]);
        else {
            local(p.a, 15);
            if (p.tag == 9)
                access(true, 15, 15, 8);
        }
        if (p.b) {
            out.constant(16, p.b, 0);
            out.emit(0x8b1001ef); // add x15,x15,x16
        }
        if (p.c) {
            if (regs.reg[p.c - 1])
                out.move(16, regs.reg[p.c - 1]);
            else {
                local(p.c - 1, 16);
                access(true, 16, 16, 8);
            }
            if (p.tag == 8 && x.h().magic != WideMir) {
                // For local arrays, also guard the actual runtime index against
                // the allocation extent. Preserve rustc's earlier panic paths.
                U last = (size_of(local_type(x, f, p.a)) - p.b - bytes(p)) / (p.d >> 16);
                out.emit(0xf100021f | (last << 10)); // cmp x16,#last
                out.emit(0x54000049);               // b.ls .+8
                out.emit(0xd4200000);               // brk #0
            }
            out.constant(17, p.d >> 16, 0);
            out.emit(0x9b113e0f); // madd x15,x16,x17,x15
        }
    }
    __device__ void read(const Arg &a, U reg, U n, U offset = 0) {
        if (a.tag == 1) {
            // Indirect tuple literals are packed in memory order. The ABI
            // reads each component separately, including inter-field padding.
            Wide v = (Wide(a.a) | (Wide(a.b) << 32)) >> (8 * offset);
            if (n < 8)
                v &= (Wide(1) << (8 * n)) - 1;
            out.constant(reg, U(v), U(v >> 32));
        } else if (a.tag == 2) {
            if (offset)
                out.constant(reg, a.b, a.c);
            else {
                symbol(a.a, reg);
                if (n == 16)
                    out.constant(reg + 1, a.b, a.c);
            }
        } else if (a.tag == 10) {
            out.constant(reg, offset ? a.c : a.a, offset ? a.d : a.b);
            if (n == 16)
                out.constant(reg + 1, a.c, a.d);
        } else if (a.tag == 11) {
            symbol(a.a, reg);
        } else if (a.tag == 12) {
            for (U i = 0; i < n; i += 8)
                out.constant(reg + i / 8, 0, 0);
        } else if (a.tag == 8 && regs.reg[a.a]) {
            for (U i = 0; i < n; i += 8)
                out.move(reg + i / 8, regs.reg[a.a] + (offset + i) / 8);
        } else {
            address(a);
            for (U i = 0; i < n; i += 8)
                access(true, reg + i / 8, 15, min(n, 8u), offset + i);
        }
    }
    __device__ void store(U reg, U n, U offset = 0) {
        for (U i = 0; i < n; i += 8)
            access(false, reg + i / 8, 15, min(n, 8u), offset + i);
    }
    __device__ void write(const Arg &dst, U reg) {
        U n = bytes(dst);
        if (dst.tag == 8 && regs.reg[dst.a]) {
            for (U i = 0; i < n; i += 8) {
                out.narrow(reg + i / 8, min(n, 8u) * 8);
                out.move(regs.reg[dst.a] + i / 8, reg + i / 8);
            }
        } else {
            address(dst);
            store(reg, n);
        }
    }
    __device__ void abi_local(bool load, U slot, U t, U &reg) {
        if (!first_size(t))
            return;
        if (U phys = regs.reg[slot]) {
            if (load)
                out.move(reg, phys);
            else {
                out.narrow(reg, first_size(t) * 8);
                out.move(phys, reg);
            }
            ++reg;
            if (second_size(t)) {
                if (load)
                    out.move(reg, phys + 1);
                else
                    out.move(phys + 1, reg);
                ++reg;
            }
            return;
        }
        local(slot, 15);
        access(load, reg++, 15, first_size(t));
        if (second_size(t))
            access(load, reg++, 15, second_size(t), second_offset(t));
    }
    __device__ void call(U target) {
        out.relocate(target, R_AARCH64_CALL26);
        out.emit(0x94000000);
    }
    __device__ void select(U pc, U frame) {
        const Ins &s = x.ins(f, pc);
        const Arg &a = s.args[0], &b = s.args[1], &dst = s.args[2];
        out.n = out.nr = 0;
        if (!pc) {
            out.save(regs.saved);
            adjust(frame, true);
            out.emit(0xa9007bfd);
            out.emit(0x910003fd);
            U reg = 0;
            for (U i = 1; i <= f.argc; ++i)
                abi_local(false, i, local_type(x, f, i), reg);
        }
        out.entry = out.n;
        U n = bytes(dst);
        if (scalar_emit(*this,s,false)) return;
        switch (s.op) {
        case Dead:
            break;
        case Aggregate: {
            U reg = 0;
            for (U i = 0; i < s.width; ++i) {
                auto &v = field(x, f, s.aux + i).value;
                read(v, reg, bytes(v));
                reg += (bytes(v) + 7) / 8;
            }
            address(dst);
            reg = 0;
            for (U i = 0; i < s.width; ++i) {
                auto &v = field(x, f, s.aux + i);
                store(reg, bytes(v.value), v.offset);
                reg += (bytes(v.value) + 7) / 8;
            }
            break;
        }
        case Copy:
            if (n) {
                read(a, 0, min(n, bytes(a)));
                if (n == 16 && bytes(a) < 16)
                    out.constant(1, 0, 0);
                write(dst, 0);
            }
            break;
        case Address:
            address(a);
            out.emit(0xaa0f03e9); // mov x9,x15
            write(dst, 9);
            break;
        case Metadata:
            read(a, 9, 8, 8);
            write(dst, 9);
            break;
        case Return: {
            U reg = 0;
            abi_local(true, 0, local_type(x, f, 0), reg);
            out.emit(0xa9407bfd);
            adjust(frame, false);
            out.restore(regs.saved);
            out.emit(0xd65f03c0);
            break;
        }
        case Goto:
            out.emit(s.aux);
            break;
        case Branch:
            read(a, 9, bytes(a));
            read(b, 10, bytes(b));
            out.emit(0xeb0a013f);
            if ((x.policy & ssa::Loops) && (x.p[f.blocks+s.aux]==pc+1 || x.p[f.blocks+s.other]==pc+1)) {
                bool yes=x.p[f.blocks+s.aux]==pc+1;
                out.emit(yes ? 0x54000040 : 0x54000041);
                out.emit(yes ? s.other : s.aux);
                atomicAdd(&x.stats->fallthrough,1u);
                break;
            }
            out.emit(0x54000041);
            out.emit(s.aux);
            out.emit(s.other);
            break;
        case Call: {
            auto &g = x.item(s.other);
            U reg = 0;
            for (U i = 0; i < s.width; ++i) {
                U t = local_type(x, g, i + 1);
                if (first_size(t))
                    read(s.args[i], reg++, first_size(t));
                if (second_size(t))
                    read(s.args[i], reg++, second_size(t), second_offset(t));
            }
            call(s.other);
            reg = 0;
            abi_local(false, s.dst, local_type(x, g, 0), reg);
            out.emit(s.aux);
            break;
        }
        case Assert: {
            read(a, 9, 1);
            U at = out.n;
            out.emit(0);
            if (b.tag) {
                read(b, 0, 8);
                read(dst, 1, 8);
            }
            symbol(s.dst, b.tag ? 2 : 0);
            call(s.width);
            out.emit(0xd4200000); // noreturn
            out.patch(at, (s.other ? 0xb5000009 : 0xb4000009) | ((out.n - at) << 5));
            out.emit(s.aux);
            break;
        }
        case Panic:
            read(a, 0, 16);
            symbol(s.dst, 2);
            call(s.width);
            out.emit(0xd4200000);
            break;
        case Unreachable:
            out.emit(0xd4200000);
            break;
        default:
            if (s.aux == 128 && s.op != Offset) {
                read(a, 9, 16);
                out.move(11, 10);
                read(b, 0, bytes(b));
                out.move(10, 0);
                if (s.op != Shl)
                    out.move(12, 1);
                out.arithmetic(s);
                if (n == 16)
                    out.move(10, 11);
                write(dst, 9);
                break;
            }
            read(a, 9, bytes(a));
            read(b, 10, bytes(b));
            if (s.op == Offset) {
                out.constant(11, s.aux, 0);
                out.emit(0x9b0b2549); // madd x9,x10,x11,x9
            } else if ((s.op == Div || s.op == Rem) && s.width == Reciprocal) {
                out.constant(11, s.dst, s.other);
                out.emit(0x9bcb7d2d); // umulh x13,x9,x11
                if (s.op == Rem)
                    out.emit(0x9b0aa5a9); // msub x9,x13,x10,x9
                else
                    out.move(9, 13);
            } else
                out.arithmetic(s);
            write(dst, 9);
        }
    }
};

__global__ void lower_memory(Image x, MemoryFragment *code, SectionPiece *layout,
                             alloc::Block *space) {
    if (x.rejected() || blockIdx.x >= x.h().items) return;
    U id = blockIdx.x;
    const Item &f = x.item(id);
    if (f.kind != 1)
        return;
    __shared__ alloc::Registers regs;
    __shared__ U slots[1024], frame;
    alloc::allocate(x, f, space, regs, true, slots);
    if (!threadIdx.x) {
        U cursor = 16;
        for (U i = 0; i < f.locals; ++i) {
            U t = local_type(x, f, i), align = alignment_of(t);
            if (space && (x.policy & ssa::Registers)) {
                if (slots[i]) cursor=max(cursor,slots[i]+size_of(t));
                continue;
            }
            cursor = (cursor + align - 1) & ~(align - 1);
            slots[i] = cursor;
            cursor += size_of(t);
        }
        frame = (cursor + 15) & ~15u;
        if (x.stats) {
            atomicAdd(&x.stats->frame,frame);
            atomicMax(&x.stats->largest,frame);
        }
    }
    __syncthreads();
    auto *fragments = code + f.first;
    for (U pc = threadIdx.x; pc < f.count; pc += blockDim.x)
        Selector{x, f, slots, fragments[pc], regs}.select(pc, frame);
    finish_offsets(x, id, f, fragments, layout);
    if (!threadIdx.x && x.h().magic == Typed) {
        SectionPiece &s = layout[id];
        s.frame = frame;
        s.saved = regs.saved;
        s.fde_size = cfi::record(nullptr, x, f, s, fragments);
    }
}
