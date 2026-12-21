#pragma once
#include "../whole-source/lex.hpp"

// SRC5 has a metadata-only response. The mapped record carries a source
// span, scalar width and checked value. No ELF is constructed or advertised.
namespace constants {
constexpr U Magic = 0x35435253;
__global__ void export_literal(const U *raw, const source::Token *tokens, U *out) {
    using namespace source;
    const char *text = reinterpret_cast<const char *>(raw + 14);
    Cursor c{text, tokens, 0, raw[2]};
    c.skip();
    auto reject = [&](U code) {
        out[0] = 16;
        out[1] = 0;
        out[2] = hir::Diagnostic;
        out[3] = code;
        out[4] = c.pos;
        out[5] = 0;
    };
    if (!c.eat(Public) || !c.take("const") || !c.ident())
        return reject(Syntax);
    U name = c.pos;
    c.advance();
    if (!c.eat(':'))
        return reject(Syntax);
    U width = c.take("u8") ? 1 : c.take("u16") ? 2 : c.take("u32") ? 4 : c.take("u64") ? 8 : 0;
    if (!width || !c.eat('=') || c.peek() != Number)
        return reject(Syntax);
    Wide value = 0, maximum = ~Wide(0) >> (64 - 8 * width);
    for (U j = 0; j < tokens[c.pos].len; ++j) {
        char ch = text[c.pos + j];
        if (!digit(ch))
            return reject(Syntax);
        U v = ch - '0';
        if (value > (maximum - v) / 10)
            return reject(Overflow);
        value = value * 10 + v;
    }
    c.advance();
    if (!c.eat(';') || c.peek() != End)
        return reject(Syntax);
    out[0] = 56;
    out[1] = 0;
    out[2] = 0x35495041;
    for (U i = 0; i < 8; i++)
        out[3 + i] = raw[6 + i];
    out[11] = name;
    out[12] = tokens[name].len;
    out[13] = width;
    out[14] = U(value);
    out[15] = U(value >> 32);
}
} // namespace constants
