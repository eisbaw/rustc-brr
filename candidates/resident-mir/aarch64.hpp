#pragma once
#include "lower.hpp"

constexpr U Registers = 10; // x19..x28 survive every call
constexpr U MaxCode = 16 + MaxOps * 20;
struct Fixup { U word, target; };
struct Code {
    U count = 0, calls = 0, branches = 0;
    U limit, *words, *labels;
    Fixup *call, *branch;

    DEVICE Code(U *scratch, Capacity cap, U id) {
        limit = 16 + 20 * cap.ops;
        words = scratch + id * (limit + 7 * cap.ops);
        labels = words + limit;
        call = reinterpret_cast<Fixup *>(labels + cap.ops);
        branch = call + cap.ops;
    }

    DEVICE void emit(U word) {
        if (count < limit) words[count] = word;
        ++count;
    }
    DEVICE void mov(U rd, U rn) { emit(0xaa0003e0 | (rn << 16) | rd); }
    DEVICE void stack(bool load, U reg, U slot) {
        emit((load ? 0xf94003e0 : 0xf90003e0) | (slot << 10) | reg);
    }
    DEVICE void save(U color, U reg) {
        if (color < Registers) mov(19 + color, reg);
        else stack(false, reg, color + 1);
    }
    template<U N>
    DEVICE void load(U rd, Operand x, const BodyStorage<N> &b) {
        if (x.literal) {
            Wide n = bits(x);
            emit(0xd2800000 | U(n & 0xffff) << 5 | rd); // MOVZ
            for (U i = 1; i < 4; ++i) {
                U part = (n >> (16 * i)) & 0xffff;
                if (part) emit(0xf2800000 | (i << 21) | (part << 5) | rd); // MOVK
            }
        } else {
            U color = b.color[x.low];
            if (color < Registers) mov(rd, 19 + color);
            else stack(true, rd, color + 1);
        }
    }
    DEVICE void jump(U opcode, U target) {
        branch[branches++] = {count, target};
        emit(opcode);
    }
};

// One instance's machine code and fixups. Stack slot 0 holds LR, the others
// save the caller's x19..x28 or hold spills. x9 and x10 are scratch registers.
// AArch64 unsigned condition codes. CSET encodes the inverse condition.
DEVICE inline U condition_code(U op) {
    return op == Lt ? 3 : op == Gt ? 8 : op == Le ? 9 : op == Ge ? 2 : op == Eq ? 0 : 1;
}

template<U N>
DEVICE inline bool select(const Def &d, const BodyStorage<N> &b, Code &c) {
    U regs = b.colors < Registers ? b.colors : Registers;
    U frame = ((b.colors + 2) & ~1u) * 8;
    c.emit(0xd10003ff | (frame << 10)); // SUB sp,sp,#frame
    c.stack(false, 30, 0);
    for (U i = 0; i < regs; ++i) c.stack(false, 19 + i, 1 + i);
    for (U i = 0; i < d.argc; ++i) {
        if (!(b.live[0] & bit(i + 1))) continue;
        // AAPCS64 leaves bits above each narrow argument unspecified.
        if (b.types[i + 1] == Char) c.emit(0x2a0003e0 | (i << 16) | i); // MOV Wn,Wn
        if (b.types[i + 1] == Byte) c.emit(0x53001c00 | (i << 5) | i); // UXTB Wn,Wn
        c.save(b.color[i + 1], i);
    }

    for (U pc = 0; pc < d.count; ++pc) {
        c.labels[pc] = c.count;
        const auto &s = b.ins[pc];
        switch (s.op) {
        case Dead: break;
        case Copy:
            c.load(9, s.src[0], b);
            c.save(b.color[s.dst], 9);
            break;
        case Add: case Sub: case Lt: case Gt: case Le: case Ge: case Eq: case Ne:
            c.load(9, s.src[0], b);
            c.load(10, s.src[1], b);
            if (s.op == Add || s.op == Sub) c.emit(s.op == Add ? 0x8b0a0129 : 0xcb0a0129);
            else {
                c.emit(0xeb0a013f); // CMP x9, x10
                c.emit(0x9a9f07e9 | ((condition_code(s.op) ^ 1) << 12)); // CSET x9
            }
            c.save(b.color[s.dst], 9);
            break;
        case Jump: c.jump(0x14000000, s.next); break;
        case Branch:
            c.load(9, s.src[0], b);
            c.jump(0xb4000009, s.next); // CBZ x9, zero
            c.jump(0x14000000, s.other);
            break;
        case Call:
            for (U i = 0; i < s.argc; ++i) c.load(i, s.src[i], b);
            c.call[c.calls++] = {c.count, s.other};
            c.emit(0x94000000); // BL with R_AARCH64_CALL26
            if (b.live[s.next] & bit(s.dst)) c.save(b.color[s.dst], 0);
            c.jump(0x14000000, s.next);
            break;
        case Return:
            c.load(0, {0, 0, 0}, b);
            for (U i = 0; i < regs; ++i) c.stack(true, 19 + i, i + 1);
            c.stack(true, 30, 0);
            c.emit(0x910003ff | (frame << 10));
            c.emit(0xd65f03c0); // RET
            break;
        default: return false;
        }
    }
    if (c.count > c.limit) return false;
    static_assert(MaxCode < (1u << 18)); // local CBZ and B signed word displacements
    for (U i = 0; i < c.branches; ++i) {
        auto fix = c.branch[i];
        U delta = c.labels[fix.target] - fix.word;
        U &op = c.words[fix.word];
        op |= op == 0x14000000 ? delta & 0x03ffffff : (delta & 0x7ffff) << 5;
    }
    return true;
}
