#!/bin/sh
# Builds bin/edit-only against the rustc on PATH. Needs a rustc that ships its compiler libraries, such as the Nix one.
set -eu
cd "$(dirname "$0")"; mkdir -p bin
root=$(rustc --print sysroot)
llvm=$(dirname "$(ldd "$root"/lib/librustc_driver-*.so 2>/dev/null | sed -n 's/.*libLLVM[^ ]* => \([^ ]*\) .*/\1/p' | head -1)")
RUSTC_BOOTSTRAP=1 EDIT_ONLY_RUSTC="$(rustc -vV)" rustc -O --edition 2024 -Cprefer-dynamic -L native="$llvm" -Clink-arg=-Wl,-rpath,"$llvm:$root/lib" edit_only.rs -o bin/edit-only
