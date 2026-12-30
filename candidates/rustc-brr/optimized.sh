#!/usr/bin/env bash
# Builds rustc the way the official one for 64-bit Arm is built: thin LTO, jemalloc, one codegen unit per crate, and profile guidance.
# (On x86-64, the official one is also optimized with BOLT, and this one is not.) build.sh calls it, and then train.sh for the Cranelift backend.
# optimized.sh HEADSTART WORK CARGO_BIN: HEADSTART has to have our patches applied and be built.
# The profile comes from what a developer does: dev profile, incremental, parallel frontend, and builds after an edit, besides
# a check and a release build. The crates are those of rustc-perf, none of which is in the benchmark suite.
# CONTROL=1 leaves our patches and those of Headstart out and trains in the same way: what is due to the training? Use another WORK for it.
# The profile stays in WORK and is used again. Result: WORK/source/rustc/build-pgo/host/stage2/bin/rustc
set -euo pipefail
here=$(dirname "$(realpath "$0")"); H=$(realpath "$1"); mkdir -p "$2"; W=$(realpath "$2"); T=$(realpath "$3"); F=$W/source; R=$F/rustc; J=${JOBS:-14}; export CARGO_BUILD_JOBS=$J
unset RUSTC_WRAPPER; mkdir -p "$W/raw"
# A copy of the source, so that work on the other one can go on.
rsync -a --delete --exclude="/rustc/build" --exclude="/rustc/build-*" --exclude="/release-work" "$H/" "$F/"
[ -z "${CONTROL:-}" ] || { git -C "$R" checkout -q -f HEAD; git -C "$R" clean -qfd; git -C "$R" submodule -q foreach 'git checkout -q -f HEAD'; [ -z "$(git -C "$R" status --short)" ]; }
# As in dist-aarch64-linux of rustc's CI. The linker setting also makes symbols protected: without it, calls between crates of the compiler go
# through the PLT. Headstart's bootstrap.toml is for developers of the compiler and has frame pointers. With remap-debuginfo, messages name files of the
# standard library as /rustc/VERSION/library/..., and not as if they were in the folder of the user.
opts=(-j "$J" --set rust.incremental=false --set build.allocator=jemalloc --set rust.lto=thin --set rust.codegen-units=1 --set rust.codegen-units-std=1
  --set rust.lld=true --set rust.bootstrap-override-lld=true --set rust.frame-pointers=false --set build.optimized-compiler-builtins=true
  --set rust.remap-debuginfo=true)
mkdir -p "$W/bin"; ln -sf "$H/rustc/build/host/ci-llvm/bin/lld" "$W/bin/ld.lld"; export PATH=$W/bin:$PATH  # the one that came with LLVM
git -C "$R" submodule update --init --depth 1 src/tools/rustc-perf
# Cargo is one of the training crates and needs OpenSSL: set OPENSSL_INCLUDE_DIR and OPENSSL_LIB_DIR if pkg-config does not find it.
train() {  # with this rustc
  local P=$R/src/tools/rustc-perf/collector/compile-benchmarks dev="-Zunstable-options --jobs-frontend=8"; [ -n "${CONTROL:-}" ] || dev=$(BRR_BACKEND=llvm "$here/brr" --flags)
  for c in cargo-0.87.1 diesel-2.2.10 externs token-stream-stress match-stress tuple-stress bitmaps-3.2.1 serde-1.0.219-new-solver ctfe-stress-5; do
    rm -rf "$W/crate"; cp -r "$P/$c" "$W/crate"; local r a; r=$(jq -r '.cargo_rustc_opts // ""' "$W/crate/perf-config.json"); a=$(jq -r '.cargo_opts // ""' "$W/crate/perf-config.json")
    run() { (cd "$W/crate" && env RUSTC="$1" RUSTC_BOOTSTRAP=1 RUSTFLAGS="$2" CARGO_PROFILE_DEV_DEBUG=line-tables-only CARGO_INCREMENTAL="$3" "$T/cargo" rustc -j4 $4 $a -- $r > "$W/last.log" 2>&1) || { echo "$c, $4 failed:"; tail -5 "$W/last.log"; return 1; } >&2; }
    run "$1" "$dev" 1 "--profile dev"
    for p in "$W"/crate/*println*.patch "$W"/crate/*new-row*.patch; do [ -e "$p" ] || continue; (cd "$W/crate" && patch -s -p1 < "$p"); run "$1" "$dev" 1 "--profile dev"; done
    run "$1" "$dev" 1 "--profile check"; run "$1" "" 0 "--release"
  done; rm -rf "$W/crate"
}
echo "$(date +%T) instrumented rustc"
[ -e "$W/rustc.profdata" ] || {
  [ -x "$R/build-pgo-gen/host/stage2/bin/rustc" ] || (cd "$R" && ./x build --stage 2 compiler library --build-dir build-pgo-gen "${opts[@]}" --set build.profiler=true --rust-profile-generate="$W/raw") 2>&1 | tail -15
  echo "$(date +%T) training"; train "$R/build-pgo-gen/host/stage2/bin/rustc"
  "$H/rustc/build/host/ci-llvm/bin/llvm-profdata" merge -o "$W/rustc.profdata" "$W/raw"; rm -rf "$W/raw" "$R/build-pgo-gen"; }
echo "$(date +%T) rustc with profile"
(cd "$R" && ./x build --stage 2 compiler library --build-dir build-pgo "${opts[@]}" --rust-profile-use="$W/rustc.profdata" --set 'rust.codegen-backends=["llvm","cranelift"]') 2>&1 | tail -15
# LLVM ignores a function whose name is not in the profile. The names contain a hash of the build settings, so all of them have to be the same.
llvm() { "$H/rustc/build/host/ci-llvm/bin/$1" "${@:2}"; }
llvm llvm-profdata show --all-functions "$W/rustc.profdata" | sed -n 's/^  \([^ ].*\):$/\1/p' | sed 's/.*;//' | sort -u > "$W/in-profile"
llvm llvm-nm --defined-only "$R"/build-pgo/host/stage2/lib/librustc_driver-*.so | awk '$2 ~ /[tT]/ {print $3}' | sed 's/\.llvm\..*//' | sort -u > "$W/in-rustc"
known=$(comm -12 "$W/in-profile" "$W/in-rustc" | wc -l); all=$(wc -l < "$W/in-rustc"); echo "$known of $all functions are in the profile"
(( known * 2 > all )) || { echo "the profile is from a build with other settings: delete $W/rustc.profdata" >&2; exit 1; }
echo "$(date +%T) done"; "$R/build-pgo/host/stage2/bin/rustc" -V
