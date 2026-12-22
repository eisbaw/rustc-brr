#pragma once
#include "../whole-memory/select.hpp"

namespace hot {
// One memory fragment per operation. The largest displacement between
// fragments must fit B.cond's signed 19-bit word displacement.
constexpr U Cond = 0xed000000;
__device__ inline bool select_switch(Image x, const Item &f, const Ins &s, U pc,
                                     MemoryFragment &out) {
    if (f.count > 262143 / (sizeof(out.words) / sizeof(U)))
        return false;
    auto edge = [&](U bb, bool ne) {
        out.emit(Cond | (U(ne) << 16) | bb);
    };
    for (U j = 0; j < s.width; ++j) {
        auto t = x.p + s.other + 3 * j;
        if (t[0] < 4096 && !t[1])
            out.emit(0xf100013f | (t[0] << 10)); // cmp x9, #imm12
        else {
            out.constant(10, t[0], t[1]);
            out.emit(0xeb0a013f);
        }
        // Invert the last test when the match is the next basic block.
        if (j + 1 == s.width && x.block_map(f)[t[2]] == pc + 1) {
            edge(s.aux, true);
            return true;
        }
        edge(t[2], false);
    }
    if (x.block_map(f)[s.aux] != pc + 1)
        out.emit(0xfe000000 | s.aux);
    return true;
}

// Valid only for the selector's private bulk-copy convention. The source
// and destination pointers never use x11 or x12. Snapshot both limbs
// before the first write, including the partially overlapping pair case.
__device__ inline void pair(MemoryFragment &out, U to, U from, U offset) {
    U fields = ((offset / 8) << 15) | (12 << 10) | 11;
    out.emit(0xa9400000 | fields | (from << 5));
    out.emit(0xa9000000 | fields | (to << 5));
}
} // namespace hot
