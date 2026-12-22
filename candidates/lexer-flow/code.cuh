#pragma once
namespace flow {
using namespace graph;

enum Action : U { BeginFlow = 80, BranchTrue, Within, UnwrapChar, Pack, Complete };
struct FlowCode : ViewCode {
    DEVICE FlowCode(Job &job, Reply *o, U p, U start, U relocation = 0)
        : ViewCode(job, o, p, start, relocation) {}

#ifdef LEXER_TOKENS
#include "../lexer-streams/code.cuh"
#else
    DEVICE void run() {
        if (j.ir[0].op != BeginFlow)
            return ViewCode::run();
        U frame = ((j.t.count + 1) * 24 + 15) & ~15u;
        put(0xa9bf7bfd);
        put(0xd10003ff | (frame << 10));
        save(0, 0);
        save(2, 0, 2);
        // Fall through by default. Count first so back edges and the late
        // assembly pass use the same instruction boundaries and frame.
        for (U i = 0; i < j.nir; ++i) {
            if (!out)
                j.pc[i] = pos;
            Inst x = j.ir[i];
            U d = x.dst, a = x.a, b = x.b;
            switch (x.op) {
            case BeginFlow:
                break;
            case Dispatch: {
                // Both ABIs have a scalar first argument. Cursor methods
                // also take a mutable result place, disjoint from self.
                read(0, b ? a : 0);
                if (!b) {
                    if (a)
                        read(1, a);
                    put(0x910003e2 | ((8 * offset(d)) << 10));
                }
                U dest = out ? out->summary[x.target].word : 0;
                put(0x94000000 | ((dest - base - pos) & 0x03ffffff));
                if (b)
                    save(0, d);
                break;
            }
            case ConstantValue:
                literal(0, a);
                save(0, d);
                break;
            case Pack:
                literal(0, a);
                save(0, d);
                if (b)
                    read(0, b);
                else
                    literal(0, 0);
                save(0, d, 1);
                break;
            case UnwrapChar:
                read(0, a, 1);
                save(0, d);
                break;
            case CopyValue:
                for (U k = 0; k < b; k++) {
                    read(0, a, k);
                    save(0, d, k);
                }
                break;
            case Add:
            case Sub:
                read(0, a);
                read(1, b);
                put(x.op == Add ? 0x8b010000 : 0xcb010000);
                save(0, d);
                break;
            case Eq:
            case Ne:
                read(0, a);
                read(1, b);
                put(0xeb01001f);
                put(x.op == Eq ? 0x1a9f17e0 : 0x1a9f07e0);
                save(0, d);
                break;
            case Invert:
                read(0, a);
                put(0x52000000);
                save(0, d);
                break;
            case Jump:
                jump(x.target);
                break;
            case Within:
                // Unsigned range test includes both endpoints.
                read(0, d);
                literal(1, a);
                put(0x4b010000);
                literal(1, b - a);
                put(0x6b01001f);
                put(0x54000048); // b.hi +8
                jump(x.target);
                break;
            case IfZero:
            case BranchTrue:
                read(0, a);
                put(x.op == IfZero ? 0x35000040 : 0x34000040);
                jump(x.target);
                break;
            case Complete:
                literal(0, 0);
                literal(1, 0);
                literal(2, 0);
                if (a)
                    read(0, a);
                if (b == 2)
                    read(1, a, 1);
                finish(frame);
                break;
            }
        }
        j.words = pos;
    }
#endif
};
} // namespace flow
