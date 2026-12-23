#!/bin/sh
# Builds bin/reuse, the wrapper, and bin/reuse-rustc, a rustc that does not write its directory, against the rustc on PATH.
# The second one needs a rustc that ships its compiler libraries, such as the Nix one. Without it, or with another rustc
# later, everything works except that a crate that changed starts from nothing in a new worktree.
set -eu
cd "$(dirname "$0")"; mkdir -p bin; rm -f bin/compiler
rustc --edition 2024 -O -Cpanic=abort -o bin/reuse store.rs & a=$!
root=$(rustc --print sysroot); llvm=$(dirname "$(ldd "$root"/lib/librustc_driver-*.so 2>/dev/null | sed -n 's/.*libLLVM[^ ]* => \([^ ]*\) .*/\1/p' | head -1)")
RUSTC_BOOTSTRAP=1 rustc -O --edition 2024 -Cprefer-dynamic -L native="$llvm" -Clink-arg=-Wl,-rpath,"$llvm:$root/lib" driver.rs -o bin/reuse-rustc & b=$!
wait $a; wait $b; bin/reuse --compiler rustc "$root" bin/compiler
