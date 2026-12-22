#pragma once

// AArch64 Rust ABI of the pinned lexer. Only the generic body and its
// closures need these private symbols. Internal calls use word pairs.
namespace lexer_library {
template<class Export>
MIR_HD bool helper(abi::Rust<Export> rust, U def) {
    auto &out = rust.out;
    switch (def) {
        case 40: { // scan_escape(char, &mut Chars, Mode) -> Result<char, EscapeError>
            U start = rust.enter(16);
            out.emit(0x2a0003e0); // mov w0,w0
            out.emit(0x53001c44); // uxtb w4,w2
            out.emit(0xaa0103e2); // mov x2,x1
            out.emit(0xaa1f03e1); // mov x1,xzr
            out.emit(0xaa1f03e3); // mov x3,xzr
            out.emit(0xaa1f03e5); // mov x5,xzr
            out.call(def);
            // x0 is the payload, x1 the discriminant. Rust packs Ok
            // at byte four and Err at byte one of a single register.
            out.emit(0xf100003f); // cmp x1,#0
            out.emit(0xd3607c09); // lsl x9,x0,#32
            out.emit(0xaa00202a); // orr x10,x1,x0,lsl #8
            out.emit(0x9a8a0120); // csel x0,x9,x10,eq
            rust.leave(start,16);
            return true;
        }
        case 49: // byte_from_char(char) -> u8
            out.emit(0x2a0003e0); // mov w0,w0
            [[fallthrough]];
        case 45: // skip_ascii_whitespace(&mut Chars)
            out.emit(0xaa1f03e1); // mov x1,xzr
            out.tail(def);
            return true;
        default: return false;
    }
}
} // namespace lexer_library
