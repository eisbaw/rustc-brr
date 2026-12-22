// A full private sum has seven payload words and one length. AArch64 q0..3
// are caller-clobbered. All slots are 64-byte aligned relative to SP.
// LDP uses a signed 7-bit scaled displacement, LDR a 12-bit unsigned one.
DEVICE void record(U slot, bool store, U reg = 31) {
    for (U i = 0; i < 4; i += 2) {
        U off = 4 * slot + i;
        if (off < 64)
            put((store ? 0xad000000 : 0xad400000) | (off << 15) | ((i + 1) << 10) | (reg << 5) | i);
        else
            for (U k = i; k < i + 2; ++k)
                put((store ? 0x3d800000 : 0x3dc00000) | ((4 * slot + k) << 10) | (reg << 5) | k);
    }
}
DEVICE void cond(U op, U target) {
    static_assert(front::Text < (1u << 18), "conditional displacement");
    put(op | ((((out ? j.pc[target] : 0) - pos) & 0x7ffff) << 5));
}
