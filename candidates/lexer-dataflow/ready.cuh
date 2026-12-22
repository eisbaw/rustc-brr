#pragma once
// Included after the inference method vocabulary. Scoped to one owner.
// A solution records either a literal/path type, a receiver-specific
// method selection or the qualifier and name of a derived associated item.
namespace infer {
struct Solution {
    U type,receiver;
    union {
        Selection selected;
        struct { U qualifier,segment; } path;
    };
};
struct Ready {
    U base;
    Solution *rows;
    U leaves,methods,progress;
    MIR_HD Solution &operator[](U site) { return rows[site-base]; }
};
}
