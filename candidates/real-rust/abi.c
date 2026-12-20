// Pass the entire x0 register, including unspecified high bits at the Rust boundary.
// Link to the exact names obtained from each GPU archive, using assembler labels.
#include <assert.h>
#include <stdint.h>

extern uint64_t word(uint64_t) __asm__(WORD);
extern uint64_t space(uint64_t) __asm__(SPACE);
extern uint64_t meta(uint64_t) __asm__(META);
extern uint64_t escape(uint64_t) __asm__(ESCAPE);

int main(void) {
    for (unsigned i = 0; i < 256; ++i) {
        int ok = (i >= 'A' && i <= 'Z') || (i >= 'a' && i <= 'z') ||
                 (i >= '0' && i <= '9') || i == '_';
        assert(word((UINT64_MAX << 8) | i) == ok);
    }
    const uint64_t mask = UINT64_MAX << 32;
    assert(space(mask | 0x2028) == 1 && space(mask | 0x202a) == 0);
    assert(meta(mask | '$') == 1 && meta(mask | 0x10024) == 0);
    assert(escape(mask | '.') == 1 && escape(mask | 127) == 1 && escape(mask | 128) == 0);
}
