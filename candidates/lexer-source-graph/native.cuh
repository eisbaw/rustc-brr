#pragma once
#include "expand.cuh"

namespace graph {
// AArch64 leaf. x0 and x1 are the input cursors, x2 is the result cursor,
// x3 holds its original address. Comparison stops at the first differing
// discriminant or active field, including nested enums and 64-bit usize.
struct Native : Code {
    DEVICE Native(Job &job, Reply *o, U p, U start, U relocation = 0) : Code{job, o, p, start, relocation} {}
    DEVICE void writeByte(U c) {
        put(0x52800006 | (c << 5)); // mov w6,#c
        put(0x38001446);            // strb w6,[x2],#1
    }
    DEVICE void decimal() {
        // Up to 20 decimal digits. Produce them backward on the stack.
        put(0xd10083ff); // sub sp,sp,#32
        put(0x910083e7); // add x7,sp,#32
        put(0xd2800148); // mov x8,#10
        put(0x9ac80885); // udiv x5,x4,x8
        put(0x9b0890a6); // msub x6,x5,x8,x4
        put(0x1100c0c6); // add w6,w6,#48
        put(0x381ffce6); // strb w6,[x7,#-1]!
        put(0xaa0503e4); // mov x4,x5
        put(0xb5ffff64); // cbnz x4,divide
        put(0x910083e8); // add x8,sp,#32
        put(0x384014e6); // ldrb w6,[x7],#1
        put(0x38001446);
        put(0xeb0800ff); // cmp x7,x8
        put(0x54ffffa1); // b.ne copy
        put(0x910083ff); // add sp,sp,#32
    }
    DEVICE void boolean() {
        put(0xb4000144); // cbz x4,false
        writeByte('t');
        writeByte('r');
        writeByte('u');
        writeByte('e');
        put(0x1400000b);
        writeByte('f');
        writeByte('a');
        writeByte('l');
        writeByte('s');
        writeByte('e');
    }
    DEVICE void run() {
        if (j.ir[0].op != Begin)
            return Code::run();
        U mode = j.ir[0].a;
        if (mode == TotalEq) {
            // assert_fields_are_eq has no runtime work after trait checking.
            put(0x52800000);
            put(0xd65f03c0);
            j.words = pos;
            return;
        }
        for (U i = 0; i < j.nir; ++i) {
            if (!out)
                j.pc[i] = pos;
            auto x = j.ir[i];
            switch (x.op) {
            case Begin:
                put(0xaa0203e3);
                break;
            case Guard:
                put(0xf100009f | (x.a << 10)); // cmp x4,#tag
                put(0x54000001 | ((((out ? j.pc[x.target] : 0) - pos) & 0x7ffff) << 5));
                break;
            case ReadTag:
            case Value:
                put(0xf8408404); // ldr x4,[x0],#8
                if (mode == CloneTrait)
                    put(0xf8008444);
                else if (mode == Format) {
                    if (x.op == Value) {
                        if (x.a == Bool)
                            boolean();
                        else
                            decimal();
                    }
                } else {
                    put(0xf8408425); // ldr x5,[x1],#8
                    put(0xeb05009f); // cmp x4,x5
                    if (mode == EqualTrait) {
                        put(0x54000060); // b.eq continue
                        put(0x52800000);
                    } else {
                        put(0x540000a0);
                        put(0x1a9f97e0); // cset w0,hi
                        put(0x1a9f27e6); // cset w6,lo
                        put(0x4b060000); // sub w0,w0,w6
                    }
                    put(0xd65f03c0);
                }
                break;
            case AppendWord:
                put(0xf9400024); // ldr x4,[x1]
                put(0xf8008444); // str x4,[x2],#8
                break;
            case Bytes:
                for (U k = 0; k < x.b; k++)
                    writeByte((x.a >> (8 * k)) & 255);
                break;
            case Join:
                jump(x.target);
                break;
            case Reject:
                put(0x12800020); // invalid discriminant
                put(0xd65f03c0);
                break;
            case Finish:
                if (mode == CloneTrait || mode == Format) {
                    put(0xcb030040); // sub x0,x2,x3
                    if (mode == CloneTrait)
                        put(0xd343fc00); // lsr x0,x0,#3
                } else
                    literal(0, mode == EqualTrait);
                put(0xd65f03c0);
                break;
            }
        }
        j.words = pos;
    }
};
} // namespace graph
