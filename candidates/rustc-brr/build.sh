#!/usr/bin/env bash
# build.sh HEADSTART OUT [WORK]: builds rustc-brr. Afterwards, OUT/brr is the command to use. OUT needs nothing else from here, and is only replaced when all is built.
# HEADSTART is a checkout of https://github.com/PowderworksCode/headstart after its scripts/setup.sh, which applies its own patches. This adds rustc.patch and cargo.patch.
# With WORK, a folder for sources and profiles, the compiler is built like the official one (optimized.sh, train.sh): that is the one to use and to measure. About 35 minutes on
# 20 cores. The profiles are used again next time, also for newer patches; delete WORK/*.profdata to make new ones.
# Without WORK, it is a test build, which is slow: compare it only with itself.
# Needs cargo and rustc 1.98 or newer in PATH, and for WORK also jq and rsync. JOBS=N if memory is short. FEATURES=vendored-openssl if OpenSSL is not installed.
set -euo pipefail
here=$(dirname "$(realpath "$0")"); repo=$(realpath "$1"); out=$(realpath -m "$2"); unset CARGO_TARGET_DIR RUSTC_WRAPPER RUSTFLAGS
export JOBS=${JOBS:-$(nproc)}; export CARGO_BUILD_JOBS=$JOBS
base=02ec0bf314ca9628844f6dbfdd6cc8a9e7ea1fe7
[ "$(git -C "$repo" rev-parse HEAD)" = $base ] || { echo "the patches are for commit $base of Headstart" >&2; exit 1; }
[ ! -e "$out" ] || [ -e "$out/brr" ] || rmdir "$out" 2> /dev/null || { echo "$out exists, and is not from this script" >&2; exit 1; }
for p in rustc cargo; do
  old=$repo/$p.brr.patch  # what the last run has applied
  if [ -e "$old" ]; then cmp -s "$old" "$here/$p.patch" && continue; git -C "$repo/$p" apply --reverse "$old"; rm "$old"; fi
  git -C "$repo/$p" apply "$here/$p.patch"; cp "$here/$p.patch" "$old"
done
(cd "$repo/rustc" && ./x build -j "$JOBS" --stage 1 compiler library rustdoc --set rust.remap-debuginfo=true --set 'rust.codegen-backends=["llvm","cranelift"]'); compiler=$repo/rustc/build/host/stage1
(cd "$repo/cargo" && cargo build --release ${FEATURES:+--features "$FEATURES"})
[ -z "${3:-}" ] || {
  mkdir -p "$3"; work=$(realpath "$3"); bin=$(dirname "$(command -v cargo)")
  "$here/optimized.sh" "$repo" "$work" "$bin"; "$here/train.sh" "$work" "$bin"; compiler=$work/source/rustc/build-pgo/host/stage2; }
new=$out.new; rm -rf "$new"; mkdir -p "$new"; cp -a "$compiler" "$new/rustc"; rm -rf "$new"/rustc/lib/rustlib/{src,rustc-src}  # links to the sources
# The wrapper tells Cargo this hash with the version of the compiler. Otherwise, crates from older patches would count as fresh.
BRR_ID=$(cat "$here"/{rustc,cargo}.patch "$here"/{wrapper,cc}.rs | sha256sum | cut -c1-16) rustc -O --edition 2024 -o "$new/wrapper" "$here/wrapper.rs"
rustc -O --edition 2024 -Cstrip=symbols -o "$new/brr-cc" "$here/cc.rs"; ln -s brr-cc "$new/brr-c++"  # it looks at the name it is called by
cp "$here/brr" "$new/brr"; cp "$repo/cargo/target/release/cargo" "$new/cargo"
"$new/rustc/bin/rustc" -V; RUSTC_BOOTSTRAP=1 "$new/cargo" -Zhelp | grep critical-path; rm -rf "$out"; mv "$new" "$out"
