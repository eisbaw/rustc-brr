#!/usr/bin/env bash
# Builds Cargo with -Zcritical-path: build.sh HEADSTART [CARGO_AND_RUSTC_BIN]
# HEADSTART is a checkout of https://github.com/PowderworksCode/headstart after its scripts/setup.sh, which applies its own patches to Cargo.
# This adds cargo.patch. Result: HEADSTART/cargo/target/release/cargo. Needs Rust 1.98 or newer; FEATURES=vendored-openssl if OpenSSL is not installed.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$1" && pwd); [ -z "${2:-}" ] || PATH=$(cd "$2" && pwd):$PATH
base=02ec0bf314ca9628844f6dbfdd6cc8a9e7ea1fe7
[ "$(git -C "$repo" rev-parse HEAD)" = $base ] || { echo "the patch is for commit $base of Headstart" >&2; exit 1; }
git -C "$repo/cargo" apply --reverse --check "$here/cargo.patch" 2> /dev/null || git -C "$repo/cargo" apply "$here/cargo.patch"
(cd "$repo/cargo" && cargo build --release ${FEATURES:+--features "$FEATURES"})
RUSTC_BOOTSTRAP=1 "$repo/cargo/target/release/cargo" -Zhelp | grep critical-path
