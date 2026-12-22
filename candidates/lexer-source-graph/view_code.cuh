#pragma once
#include "views.cuh"

namespace graph {
struct ViewCode : Native {
    DEVICE ViewCode(Job &job, Reply *o, U p, U start, U relocation = 0)
        : Native(job, o, p, start, relocation) {}
    DEVICE U offset(U i, U part = 0) { return 3 * i + part; }
    DEVICE void read(U reg, U i, U part = 0) { put(0xf94003e0 | (offset(i, part) << 10) | reg); }
    DEVICE void save(U reg, U i, U part = 0) { put(0xf90003e0 | (offset(i, part) << 10) | reg); }
    DEVICE U width(U i) {
        U t = j.facts[i].type;
        return t == CursorView                                                                ? 3
               : t == CharsType || t == StringSlice || t == OptionalSize || t == OptionalChar ? 2
                                                                                              : 1;
    }
    DEVICE void copy(U a, U dst) {
        for (U k = 0; k < width(a); ++k) {
            read(0, a, k);
            save(0, dst, k);
        }
    }
    DEVICE void finish(U frame) {
        read(3, 0, 2);
        put(0xa9000460); // stp x0,x1,[x3]
        put(0xf9000862); // str x2,[x3,#16]
        put(0x910003ff | (frame << 10));
        put(0xa8c17bfd);
        put(0xd65f03c0);
    }
    // Valid UTF-8 slice in x0:x1, number of code points to skip in x2.
    // Return the unconsumed suffix and Option<char> in x3:x4.
    DEVICE void advance() {
        put(0xd2800003); // mov x3,0
        put(0xb4000341); // cbz x1,end
        put(0x38401404); // ldrb w4,[x0],1
        put(0xd1000421); // sub x1,x1,1
        put(0x36380264); // tbz w4,7,decoded
        put(0xd2800025);
        put(0x7103809f); // cmp w4,224
        put(0x54000062);
        put(0x12001084); // and w4,w4,31
        put(0x14000008);
        put(0xd2800045);
        put(0x7103c09f); // cmp w4,240
        put(0x54000062);
        put(0x12000c84);
        put(0x14000003);
        put(0xd2800065);
        put(0x12000884);
        put(0x38401406); // ldrb w6,[x0],1
        put(0xd1000421);
        put(0x120014c6); // and w6,w6,63
        put(0x2a0418c4); // orr w4,w6,w4,lsl 6
        put(0xf10004a5);
        put(0x54ffff61);
        put(0xb4000062); // cbz x2,some
        put(0xd1000442);
        put(0x17ffffe8);
        put(0xd2800023);
    }
#ifdef LEXER_REGISTER_ABI
#include "../lexer-runtime/registers.cuh"
#endif
    DEVICE void run() {
        if (j.ir[0].op != ViewBegin)
            return Native::run();
#ifdef LEXER_REGISTER_ABI
        if (leaf())
            return;
#endif
        U frame = ((j.t.count + 1) * 24 + 15) & ~15u;
        put(0xa9bf7bfd);
        put(0xd10003ff | (frame << 10));
        save(0, 0);
        save(1, 0, 1);
        save(2, 0, 2);
        for (U i = 0; i < j.nir; ++i) {
            if (!out)
                j.pc[i] = pos;
            Inst x = j.ir[i];
            U d = x.dst, a = x.a, b = x.b;
            switch (x.op) {
            case ViewBegin:
                break;
            case Input:
                read(3, 0);
                put(0xa9400460); // ldp x0,x1,[x3]
                save(0, d);
                save(1, d, 1);
                if (width(d) == 3) {
                    put(0xf9400862);
                    save(2, d, 2);
                }
                break;
            case IndexParam:
                read(0, 0, 1);
                save(0, d);
                break;
            case Scalar:
                literal(0, a);
                save(0, d);
                break;
            case Project:
                read(0, a, b);
                save(0, d);
                if (!b) {
                    read(0, a, 1);
                    save(0, d, 1);
                }
                break;
            case MakeCursor:
                copy(a, d);
                read(0, b);
                save(0, d, 2);
                break;
            case MoveView:
                copy(a, d);
                break;
            case Length:
                read(0, a, 1);
                save(0, d);
                break;
            case Empty:
                read(0, a, 1);
                put(0xf100001f);
                put(0x1a9f17e0);
                save(0, d);
                break;
            case Prefix:
                read(0, a);
                read(1, a, 1);
                literal(2, 0);
                put(0xf100003f | x.target << 10);            // cmp x1,#bytes
                put(0x54000003 | ((2 + 4 * x.target) << 5)); // b.lo store
                literal(2, 1);
                for (U k = 0; k < x.target; k++) {
                    put(0x39400003 | (k << 10)); // ldrb w3,[x0,#k]
                    put(0x7100007f | (((b >> (8 * k)) & 255) << 10));
                    put(0x1a9f17e3); // cset w3,eq
                    put(0x0a030042); // and w2,w2,w3
                }
                save(2, d);
                break;
            case Search:
                read(0, a);
                read(1, a, 1);
                read(2, b);
                put(0xd2800004);
                put(0xd2800003);
                put(0xeb01009f); // cmp x4,x1
                put(0x540000e2); // b.hs end
                put(0x38646805); // ldrb w5,[x0,x4]
                put(0x6b0200bf); // cmp w5,w2
                put(0x54000060);
                put(0x91000484);
                put(0x17fffffa);
                put(0xd2800023);
                save(3, d);
                save(4, d, 1);
                break;
            case Advance:
            case Pick:
                read(0, a);
                read(1, a, 1);
                if (b)
                    read(2, b);
                else
                    literal(2, 0);
                literal(4, 0);
                advance();
                if (x.op == Advance) {
                    read(5, 0);
                    put(0xa90004a0); // stp x0,x1,[x5]
                }
                save(3, d);
                save(4, d, 1);
                break;
            case OrElse:
                read(0, a);
                read(1, a, 1);
                read(2, b);
                put(0xf100001f);
                put(0x9a821020); // csel x0,x1,x2,ne
                save(0, d);
                break;
            case Absent:
                save(31, d);
                save(31, d, 1);
                break;
            case Present:
                literal(0, 1);
                save(0, d);
                read(0, a);
                save(0, d, 1);
                break;
            case Propagate:
                read(0, a);
                put(0xb5000120); // cbnz x0,+9
                literal(1, 0);
                literal(2, 0);
                finish(frame);
                read(0, a, 1);
                save(0, d);
                break;
            case Difference:
                read(0, a);
                read(1, b);
                put(0xcb010000);
                save(0, d);
                break;
            case Negation:
                read(0, a);
                put(0x52000000);
                save(0, d);
                break;
            case Dispatch: {
                read(0, 0);
                literal(1, 0);
                put(0x910003e2 | ((8 * offset(d)) << 10));
                U dest = out ? out->summary[x.target].word : 0;
                put(0x94000000 | ((dest - base - pos) & 0x03ffffff));
                break;
            }
            case SkipUnless:
                read(0, a);
                put(0x35000040);
                jump(x.target);
                break;
            case ShortCircuit:
                read(0, a);
                save(0, d);
                put(0x34000040);
                jump(x.target);
                break;
            case Ignore:
                jump(x.target);
                break;
            case Output:
                read(0, a);
                if (width(a) > 1)
                    read(1, a, 1);
                else
                    literal(1, 0);
                if (width(a) > 2)
                    read(2, a, 2);
                else
                    literal(2, 0);
                finish(frame);
                break;
            }
        }
        j.words = pos;
    }
};
} // namespace graph
