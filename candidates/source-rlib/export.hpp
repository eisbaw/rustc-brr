#pragma once

// SRC2 carries a 32-byte ASCII namespace (StableCrateId and input fingerprint)
// instead of SRC1's crate label. Put a typed row directly after each NUL-terminated
// ELF function name in .strtab. The name binds the ABI as well, so stale metadata
// cannot silently resolve a different signature. The linker ignores the extra rows.
namespace source {
constexpr U LibraryMagic = 0x32435253;
__device__ inline void library_symbol(char *s, hir::Function &f, U offset) {
    // g32<namespace>_<argc><arg0..2><result>_<identifier>\0
    // <offset in hex><visibility><argc><arg0..2><result>\0
    static_assert(36 + 6 + 63 + 1 + 15 <= 4 * NameWords);
    for (U j = f.length; j > 36; --j)
        s[j + 5] = s[j - 1];
    f.length += 6;
    auto tag = [](U t) { return t >= hir::AdtBase ? 'A' + t - hir::AdtBase : '0' + t; };
    s[36] = '0' + f.argc;
    for (U j = 0; j < 3; ++j)
        s[37 + j] = tag(f.args[j]);
    s[40] = tag(f.result);
    s[41] = '_';
    for (U j = 0; j < 8; ++j)
        s[f.length++] = "0123456789abcdef"[(offset >> (28 - j * 4)) & 15];
    s[f.length++] = '0' + (f.mutable_args >> 16);
    s[f.length++] = '0' + f.argc;
    for (U j = 0; j < 3; ++j)
        s[f.length++] = tag(f.args[j]);
    s[f.length++] = tag(f.result);
    s[f.length++] = 0;
}
} // namespace source
