// Additional operations for the token graph's private calling convention.
enum Extended : U {
    Part = 86,
    StartSum,
    AppendField,
    SealSum,
    Miss,
    MissRange,
    DecimalDigit,
    Nonempty,
#ifdef RAW_LITERALS
    FrameField,
    SetField,
    ZeroPart,
#endif
#ifdef RAW_ESCAPES
    ScanMode,
    NextScalar,
    Ascii,
    DecodeHex,
    ScalarValue,
    SameOption,
    Sum32,
#endif
#ifdef RAW_ITERATOR
    ReadCapture,
    WriteCapture,
    Absent,
    EmptySlice,
    LastField,
    SliceFrom,
#ifdef RAW_STRINGS
    PrepareCallback,
    InvokeCallback,
    LocalNext,
    ByteAt,
    Increment,
    Utf8Width,
#endif
#endif
};
#ifdef RAW_ITERATOR
static constexpr U FunctionAddress = 4;
#ifdef RAW_STRINGS
static constexpr U WithScalar = 5;
#endif
#endif
DEVICE U offset(U i, U part = 0) { return 8 * i + part; }
DEVICE void read(U reg, U i, U part = 0) { put(0xf94003e0 | (offset(i, part) << 10) | reg); }
DEVICE void save(U reg, U i, U part = 0) { put(0xf90003e0 | (offset(i, part) << 10) | reg); }
DEVICE void address(U reg, U i) {
    U bytes = i * 64;
    if (bytes >= 4096)
        put(0x914003e0 | ((bytes >> 12) << 10) | reg);
    put(0x91000000 | ((bytes & 4095) << 10) | ((bytes >= 4096 ? reg : 31) << 5) | reg);
}
DEVICE void reserve(U frame, bool release) {
    U op = release ? 0x910003ff : 0xd10003ff;
    if (frame >= 4096)
        put(op | 0x400000 | ((frame >> 12) << 10));
    if (frame & 4095)
        put(op | ((frame & 4095) << 10));
}
DEVICE void prologue() {
    U frame = (j.t.count + 1) * 64;
    put(0xa9bf7bfd);
    reserve(frame, false);
    save(0, 0);
    save(1, 0, 1);
    save(2, 0, 2);
}
#ifdef LEXER_REGISTER_ABI
#include "../lexer-runtime/aggregate.cuh"
#endif
DEVICE void instruction(U i) {
    U frame = (j.t.count + 1) * 64;
    auto x = j.ir[i];
    U d = x.dst, a = x.a, b = x.b;
    switch (x.op) {
#ifdef RAW_STRINGS
#include "../lexer-string-callbacks/emit.cuh"
#endif
#ifdef RAW_LITERALS
    case FrameField:
        read(3, 0);
        put(0xf9400060 | (a << 10)); // ldr x0,[x3,#8*a]
        save(0, d, b);
        break;
    case SetField:
        read(0, a, b);
        save(0, d, x.target);
        break;
    case ZeroPart:
        save(31, d, b);
        break;
#endif
#ifdef RAW_ESCAPES
#include "../lexer-escapes/code.cuh"
#endif
    case BeginFlow:
        break;
#ifdef RAW_ITERATOR
#include "../lexer-iterator-source/emit.cuh"
#endif
    case Dispatch: {
#ifdef RAW_ITERATOR
        if (b == FunctionAddress) {
            read(3, 0);
            put(0xa9400460);
            save(0, d);
            save(1, d, 1);
            U dest = out ? out->summary[x.target].word : 0;
            // adr x0,closure. All entries are aligned, with a 64 KiB text limit.
            put(0x10000000 | (((dest - base - pos) & 0x7ffff) << 5));
            save(0, d, 2);
            break;
        }
#endif
        if (b == 1)
            read(0, a);
        else {
            if (b == 2) {
                address(0, a);
                address(1, x.next);
                // The record constructor writes only its active fields.
                for (U k = 0; k < 7; ++k)
                    save(31, d, k);
#ifdef RAW_STRINGS
            } else if (b == WithScalar) {
                address(0, a);
                read(1, x.next);
#endif
            } else if (b == 3)
                address(0, a);
            else {
                read(0, 0);
                if (a)
                    read(1, a);
            }
            address(2, d);
        }
        U dest = out ? out->summary[x.target].word : 0;
        put(0x94000000 | ((dest - base - pos) & 0x03ffffff));
#ifdef RAW_ITERATOR
        if (b == 2)
            save(0, d, 7);
#endif
        if (b == 1)
            save(0, d);
        break;
    }
    case front::Parameter:
        read(0, 0, a);
        save(0, d);
        break;
    case ConstantValue:
        literal(0, a);
        save(0, d);
        break;
    case Part:
        read(0, a);
        save(0, d, b);
        break;
    case StartSum:
        address(10, d);
        literal(0, a);
        put(0xf8008540); // str x0,[x10],8
        for (U k = 1; k < 7; k++)
            save(31, d, k);
        break;
    case AppendField:
        if (!b) {
            read(0, a);
            put(0xf8008540);
        } else {
            address(11, a);
            read(12, a, 7);
            put(0xf8408560); // ldr x0,[x11],8
            put(0xf8008540);
            put(0xf100058c);
            put(0x54ffffa1);
        }
        break;
    case SealSum:
        address(11, d);
        put(0xcb0b014a); // sub x10,x10,x11
        put(0xd343fd4a); // lsr x10,x10,3
        save(10, d, 7);
        break;
    case Nonempty:
        read(0, a);
        put(0xb5000040);
        put(0xd4200000);
        break;
    case UnwrapChar:
        read(0, a, 1);
        save(0, d);
        break;
    case DecimalDigit:
        read(0, a);
        put(0x5100c000);
        put(0x7100281f);
        put(0x1a9f27e0);
        save(0, d);
        break;
    case CopyValue:
#ifdef LEXER_REGISTER_ABI
        if (b == 8 && !x.target) {
            record(a, false);
            record(d, true);
            break;
        }
#endif
        for (U k = 0; k < b; k++) {
            read(0, a, k + x.target);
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
    case Le:
    case Gt:
        read(0, a);
        read(1, b);
        put(0xeb01001f);
        put(x.op == Eq   ? 0x1a9f17e0
            : x.op == Ne ? 0x1a9f07e0
            : x.op == Le ? 0x1a9f87e0
                         : 0x1a9f97e0);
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
    case Miss:
    case MissRange:
        read(0, d, x.next);
#ifdef LEXER_REGISTER_ABI
        if (x.op == Miss && a < 4096) {
            put(0x7100001f | (a << 10));
            cond(0x54000001, x.target); // b.ne
            break;
        }
#endif
        literal(1, a);
        if (x.op == MissRange) {
            put(0x4b010000);
            literal(1, b - a);
        }
        put(0x6b01001f);
        put(x.op == Miss ? 0x54000040 : 0x54000049); // b.eq / b.ls +8
        jump(x.target);
        break;
    case IfZero:
    case BranchTrue:
        read(0, a);
#ifdef LEXER_REGISTER_ABI
        cond(x.op == IfZero ? 0x34000000 : 0x35000000, x.target);
#else
        put(x.op == IfZero ? 0x35000040 : 0x34000040);
        jump(x.target);
#endif
        break;
    case Complete:
        read(3, 0, 2);
#ifdef LEXER_REGISTER_ABI
        if (a && b == 8) {
            record(a, false);
            record(0, true, 3);
        } else
#endif
        for (U k = 0; k < 3 || k < b; k++) {
            if (a && k < b)
                read(0, a, k);
            put(0xf9000060 | (k << 10) | (a && k < b ? 0 : 31));
        }
        reserve(frame, true);
        put(0xa8c17bfd);
        put(0xd65f03c0);
        break;
    }
}
#if defined(STREAM_WARP) && defined(__CUDACC__)
#include "../lexer-streams-parallel/layout.cuh"
#endif
DEVICE void run() {
    if (j.ir[0].op != BeginFlow)
        return ViewCode::run();
#if !defined(STREAM_WARP) || !defined(__CUDACC__)
    prologue();
    for (U i = 0; i < j.nir; ++i) {
        if (!out)
            j.pc[i] = pos;
        instruction(i);
    }
    j.words = pos;
#endif
}
