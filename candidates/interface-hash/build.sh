#!/usr/bin/env bash
# Builds the compiler and the wrapper: build.sh HEADSTART [CARGO_AND_RUSTC_BIN]
# HEADSTART is a checkout of https://github.com/PowderworksCode/headstart after its scripts/setup.sh, which applies its own patches.
# This adds rustc.patch. Result: HEADSTART/rustc/build/host/stage1/bin/rustc, a test build (compare it only with itself), and ./cutoff.
# optimized.sh makes one that can be compared with an official compiler.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$1" && pwd); bin=${2:+$2/}
base=02ec0bf314ca9628844f6dbfdd6cc8a9e7ea1fe7
[ "$(git -C "$repo" rev-parse HEAD)" = $base ] || { echo "the patch is for commit $base of Headstart" >&2; exit 1; }
# An older version of the patch fits neither way, and git says so.
git -C "$repo/rustc" apply --reverse --check "$here/rustc.patch" 2> /dev/null || git -C "$repo/rustc" apply "$here/rustc.patch"
(cd "$repo/rustc" && ./x build --stage 1 compiler library)
"${bin}rustc" -O --edition 2024 -o "$here/cutoff" "$here/cutoff.rs"
"$repo/rustc/build/host/stage1/bin/rustc" -vV
