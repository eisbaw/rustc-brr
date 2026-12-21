#pragma once
#include "../whole-backend/select.hpp"

// DWARF 2 .eh_frame. Libraries propagate directly. Programs have a
// personality pointer and a cleanup table for each frame.
namespace cfi {
constexpr U CieSize = 20;
constexpr U ProgramCieSize = 28;
__device__ void program_cie(unsigned char *out) {
    constexpr unsigned char bytes[ProgramCieSize] = {
        24,   0,    0, 0,    0,  0, 0,    0, 1, 'z', 'P', 'L',
        'R',  0,    1, 0x78, 30, 7, 0x9b, 0, 0, 0,   0, // indirect personality pointer, signed
                                                        // pcrel32
        0x1b, 0x1b,                                     // LSDA and FDE signed pcrel32
        0x0c, 31,   0};
    for (U j = 0; j < ProgramCieSize; ++j)
        out[j] = bytes[j];
}
__device__ void cie(unsigned char *out) {
    constexpr unsigned char bytes[CieSize] = {
        16,0,0,0, 0,0,0,0, 1,'z','R',0,
        1,0x78,30, // code alignment 1, data alignment -8, return address x30
        1,0x1b,    // DW_EH_PE_pcrel | DW_EH_PE_sdata4
        0x0c,31,0  // CFA = sp
    };
    for (U i = 0; i < CieSize; ++i)
        out[i] = bytes[i];
}

struct Frame {
    unsigned char *dest; // null during the sizing pass
    U size = 0, pc = 0;
    __device__ void byte(U v) {
        if (dest)
            dest[size] = v;
        ++size;
    }
    __device__ void word(U v) {
        for (U i = 0; i < 32; i += 8)
            byte(v >> i);
    }
    __device__ void uleb(U v) {
        while (v >= 128) {
            byte(v | 128);
            v >>= 7;
        }
        byte(v);
    }
    __device__ void advance(U bytes = 4) {
        pc += bytes;
        if (bytes <= 63)
            byte(0x40 | bytes);
        else {
            byte(0x04); // advance_loc4
            word(bytes);
        }
    }
    __device__ void cfa(U offset) {
        byte(0x0e); // def_cfa_offset
        uleb(offset);
    }
    __device__ void adjust(U frame, U base, bool push) {
        if (push) {
            for (U i = 0; i < frame / 4096; ++i) {
                advance();
                cfa(base + (i + 1) * 4096);
                advance(); // stack probe
            }
            advance();
            cfa(base + frame);
        } else {
            advance();
            cfa(base + (frame & ~4095u));
            if (frame >= 4096) {
                advance();
                cfa(base);
            }
        }
    }
    __device__ void pair(U reg, U distance) {
        byte(0x80 | reg); // offset
        uleb(distance / 8);
        byte(0x80 | (reg + 1));
        uleb(distance / 8 - 1);
    }
    __device__ void restore(U reg) {
        advance();
        byte(0xc0 | reg); // restore
        byte(0xc0 | (reg + 1));
    }
};

// The PC is relative to the function symbol. Each Return fragment ends
// with ldp fp,lr, one or two ADDs, the preserved pairs and RET. Restore
// the body rules at the next PC even if this is a cold early return.
template <class F>
__device__ U record(unsigned char *dest, Image x, const Item &f, const SectionPiece &s,
                    const F *code) {
    Frame w{dest};
    w.word(dest ? s.fde_size - 4 : 0);
    w.word(dest ? s.fde + 4 : 0);
    w.word(0); // R_AARCH64_PREL32
    w.word(s.size);
    w.byte(x.unwind() ? 4 : 0);
    if (x.unwind())
        w.word(0);
    for (U i = 0; i < s.saved; ++i) {
        w.advance();
        w.cfa(16 * (i + 1));
        w.pair(19 + 2 * i, 16 * (i + 1));
    }
    w.adjust(s.frame, 16 * s.saved, true);
    w.advance();
    // GPU7 reserves two outgoing AAPCS64 stack argument slots below FP/LR.
    w.pair(29, 16 * s.saved + s.frame - (x.h().magic == WideMir ? 16 : 0));
    for (U i = 0; i < f.count; ++i) {
        if (x.ins(f, i).op != Return)
            continue;
        U end = code[i].offset + code[i].n;
        U epilogue = 3 + (s.frame >= 4096) + s.saved;
        w.advance(4 * (end - epilogue) - w.pc);
        w.byte(0x0a); // remember_state
        w.restore(29);
        w.adjust(s.frame, 16 * s.saved, false);
        for (U j = s.saved; j; --j) {
            w.restore(19 + 2 * (j - 1));
            w.cfa(16 * (j - 1));
        }
        w.advance();
        w.byte(0x0b); // restore_state
    }
    while (w.size % 4)
        w.byte(0);
    return w.size;
}
// One row per call, even when it only propagates. The personality treats
// gaps as non-unwinding. Landing pads are exactly two instructions long.
template <class F> __device__ U lsda(unsigned char *dest, Image x, const Item &f, const F *code) {
    Frame w{dest};
    w.byte(0xff);
    w.byte(0xff);
    w.byte(3);        // implicit LPStart, no catch types, udata4
    w.uleb(1u << 14); // fixed three-byte placeholder
    for (U pc = 0; pc < f.count; ++pc) {
        const auto &s = x.ins(f, pc);
        const auto &frag = code[pc];
        if (frag.overflowed())
            return 0;
        for (U j = 0; j < frag.n; ++j) {
            U word = frag.words[j];
            if (word != 0x94000000 && word != 0xd63f01c0)
                continue;
            bool cleanup =
                (s.op == wide::Check || s.op == wide::Drop || s.op == wide::Invoke) && s.args[1].d;
            w.word(4 * (frag.offset + j));
            w.word(4);
            w.word(cleanup ? 4 * (frag.offset + frag.n - 2) : 0);
            w.byte(0);
            break; // a second BL can only be the abort-on-double-panic handler
        }
    }
    if (dest) {
        U n = w.size - 6;
        dest[3] = (n & 127) | 128;
        dest[4] = ((n >> 7) & 127) | 128;
        dest[5] = n >> 14;
    }
    return w.size;
}
} // namespace cfi
