#pragma once
#include "../lexer-module/schedule.cuh"

namespace lexer_library {
using namespace native;

namespace abi {
// Export identities of the pinned lexer projection. A private entry is
// addressed by the same DefId in the resident module's layout.
enum Entry : U {
    Character=22, String=24, Byte=26, ByteString=28, RawString=31, RawBytes=33,
    Single=37, Double=38, Bytes=39, Shebang=61, First=62, Tokenize=63,
    Next=65, Whitespace=66, IdStart=67, IdContinue=68
};

template<class Export> struct Rust {
    Export &out;

    MIR_HD U enter(U bytes) {
        U start=out.here();
        out.emit(0xa9807bfd|(((-bytes/8)&127)<<15)); // stp x29,x30,[sp,#-bytes]!
        out.emit(0x910003fd);                        // mov x29,sp
        return start;
    }
    MIR_HD void leave(U start,U bytes) {
        out.emit(0xa8c07bfd|((bytes/8)<<15)); // ldp x29,x30,[sp],#bytes
        out.emit(0xd65f03c0);                 // ret
        out.frame(start,out.here(),bytes);
    }

    // Private first_token returns seven words in x0..x6. The private
    // iterator's next writes the same row through its second argument.
    // Rust uses x8 as the indirect return pointer for both 32-byte layouts.
    MIR_HD void token(U def) {
        U bytes=def==Next ? 80 : 32;
        U start=enter(bytes);
        out.emit(0xf9000be8); // str x8,[sp,#16]
        if (def==Next) out.emit(0x910063e1); // add x1,sp,#24
        out.call(def);
        if (def==Next) {
            for (U reg=0; reg<7; ++reg)
                out.emit(0xf94003e0|((reg+3)<<10)|reg); // ldr xreg,[sp,#24+8*reg]
        }
        out.emit(0xf9400bf1); // ldr x17,[sp,#16]
        // The literal payload occupies tags 0..7, the outer alternatives
        // use their source ordinal + 8. Option::None has tag 255.
        out.emit(0x91002009); // add x9,x0,#8
        out.emit(0xf100141f); // cmp x0,#5 (Literal)
        out.emit(0x9a890029); // csel x9,x1,x9,eq
        if (def==Next) {
            out.emit(0xd2801fec); // mov x12,#255
            out.emit(0xf100001f|(iterator_backend::NoToken<<10));
            out.emit(0x9a890189); // csel x9,x12,x9,eq
        }
        // Byte 1 is a flag for BlockComment/Lifetime, otherwise the first
        // literal byte. Raw literals move their aligned hash count to +8.
        out.emit(0xf100153f); // cmp x9,#5
        out.emit(0x9a82806a); // csel x10,x3,x2,hi
        out.emit(0x9a83808b); // csel x11,x4,x3,hi
        out.emit(0xf1001d3f); // cmp x9,#7
        out.emit(0x9a8a802a); // csel x10,x1,x10,hi
        out.emit(0x39000229); // strb w9,[x17]
        out.emit(0x3900062a); // strb w10,[x17,#1]
        out.emit(0x39000a2b); // strb w11,[x17,#2]
        out.emit(0xf9000622); // str x2,[x17,#8]
        out.emit(0xf9000a25); // str x5,[x17,#16]
        out.emit(0xf9000e26); // str x6,[x17,#24]
        leave(start,bytes);
    }

    MIR_HD void scalar(U def) {
        // Result<T,(usize,EscapeError)> uses EscapeError's 255 niche for
        // Ok. Both the char and u8 occupy the low bytes of the offset slot.
        U start=enter(32);
        out.emit(0xf9000be8); // str x8,[sp,#16]
        out.call(def);
        out.emit(0xf9400be8); // ldr x8,[sp,#16]
        out.emit(0xd1000421); // sub x1,x1,#1
        out.emit(0xf9000100); // str x0,[x8]
        out.emit(0x39002101); // strb w1,[x8,#8]
        leave(start,32);
    }

    MIR_HD void stream(U def) {
        // Borrow (&mut F, reified call_mut) synchronously as the private
        // callback environment. Its adapter tail-calls the Rust receiver
        // so unwinding resumes at the private call site with LR intact.
        U start=enter(32);
        out.emit(0xa9010fe2); // stp x2,x3,[sp,#16]
        out.emit(0x910043e2); // add x2,sp,#16
        U adr=out.here();
        out.emit(0x10000003); // adr x3,adapter
        out.call(def);
        leave(start,32);
        out.patch(adr,0x10000003|((out.here()-adr)<<5));

        // x0 = context, x1..2 = Range, x3 = value, x4 = one-based error.
        // SUBS sets carry for Err. In both Rust ABIs x0..2 pass through
        // after peeling the outer callback environment.
        out.emit(0xa9402400); // ldp x0,x9,[x0]
        out.emit(0xf1000484); // subs x4,x4,#1
        if (def==ByteString || def==RawBytes) {
            out.emit(0x9a843064); // csel x4,x3,x4,lo
            out.emit(0x9a9f37e3); // cset x3,hs
        } else {
            // Result<char,EscapeError> is one i64 with the discriminant
            // in byte 0, the error in byte 1 and the scalar at byte 4.
            out.emit(0x9a8433e4); // csel x4,xzr,x4,lo
            out.emit(0x9a9f37ea); // cset x10,hs
            out.emit(0xaa038143); // orr x3,x10,x3,lsl #32
            out.emit(0xaa042063); // orr x3,x3,x4,lsl #8
        }
        out.emit(0xd61f0120); // br x9
    }
    MIR_HD bool emit(U def) {
        switch (def) {
        case First: case Next: token(def); break;
        case Character: case Byte: scalar(def); break;
        case String: case ByteString: case RawString: case RawBytes: stream(def); break;
        case Tokenize: {
            U start=enter(32);
            out.emit(0x910043e2); // add x2,sp,#16
            out.call(def);
            out.emit(0xa94107e0); // ldp x0,x1,[sp,#16] (FromFn's captured slice)
            leave(start,32);
            break;
        }
        case Shebang: {
            U start=enter(16);
            out.call(def);
            out.emit(0xaa0003e9); // mov x9,x0
            out.emit(0xaa0103e0); // mov x0,x1 (Option tag)
            out.emit(0xaa0903e1); // mov x1,x9 (byte count)
            leave(start,16);
            break;
        }
        case Whitespace: case IdStart: case IdContinue:
            out.emit(0x2a0003e0); // mov w0,w0 (zero-extend char)
            out.tail(def);
            break;
        case Single: case Double: case Bytes:
            out.emit(0x53001c00); // uxtb w0,w0 (Mode)
            out.emit(0xaa1f03e1); // mov x1,xzr (private pair padding)
            out.tail(def);
            break;
        default: return false;
        }
        return true;
    }
};
} // namespace abi

template<class Export> MIR_HD bool handwritten(Export &out,U def) {
    return abi::Rust<Export>{out}.emit(def);
}
} // namespace lexer_library
