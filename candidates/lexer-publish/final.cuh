// Bits above the seven four-bit usage fields live only during the reduction.
// An unresolved call anywhere in the function preserves the old conservative
// summary. A scalar operation cannot capture the caller's return place.
static constexpr U HasInvoke = 1u << 28, FoldedReturn = 1u << 29;
MIR_HD U callUsage(U pc) const {
    const auto &slot = e.slots[pc];
    bool folded = false;
    if (e.rows[b].kind && slot.block && !slot.packed) {
        const auto &frag = e.w.fragments[pc];
        if (frag.failure || !frag.count)
            return Invalid;
        // A non-packed block starts with its single-byte operation.
        U op = frag.words[0] & 255;
        // The exporter also turns discriminant reads into op 20 and
        // unreachable_unchecked into Impossible. Neither invokes a callee.
        if (op == 20 || op == Impossible)
            return 0;
        folded = op >= specialize::StrLen && op <= specialize::CharAscii;
    }
    if (folded)
        return returns(pc) ? FoldedReturn : 0;
    return HasInvoke | (returns(pc) ? Escapes : 0);
}
