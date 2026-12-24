#!/usr/bin/env bash
# train.sh WORK CARGO_BIN: gives the Cranelift backend of our optimized compiler a profile. Builds it with counters, compiles crates of rustc-perf with
# it (none is one of the four projects of the benchmark, but they share a few dependencies), and builds it again with the profile.
# After optimized.sh of ../interface-hash, with the same WORK and CARGO_BIN; bootstrap-pgo.patch has to be in its sources before. The settings of the
# build are read from that script (or from SETTINGS), because a profile only fits a build with the same ones. The OpenSSL variables are needed here too.
set -euo pipefail
W=$(realpath "$1"); T=$(realpath "$2"); R=$W/source/rustc; export CARGO_BUILD_JOBS=${J:=${JOBS:-14}} PATH=$W/bin:$PATH; unset RUSTC_WRAPPER
# shellcheck source=/dev/null
source <(sed -n '/^opts=/,/^  --set.*)$/p' "${SETTINGS:-$(dirname "$(realpath "$0")")/../interface-hash/optimized.sh}"); (( ${#opts[@]} > 10 )) || { echo "no settings found" >&2; exit 1; }
opts+=(--set build.profiler=true --rust-profile-use="$W/rustc.profdata" --set 'rust.codegen-backends=["llvm","cranelift"]'); X=$R/build-pgo/host/stage2; N=$R/build-pgo/host/ci-llvm/bin
build() { (cd "$R" && ./x build --stage 2 compiler library --build-dir build-pgo "${opts[@]}" --set "pgo.cranelift.$1=\"$2\"") > "$W/clif-$1.log" 2>&1 || { tail -30 "$W/clif-$1.log"; exit 1; }; }
before=$(sha256sum "$X"/lib/librustc_driver-*.so)
rm -rf "$W/clif-raw"; mkdir "$W/clif-raw"; echo "$(date +%T) with counters"; build generate "$W/clif-raw"
echo "$(date +%T) training"
for c in cargo-0.87.1 diesel-2.2.10 serde-1.0.219-new-solver bitmaps-3.2.1 match-stress tuple-stress; do for f in "" "-Zcranelift-single-pass-regalloc" "-Copt-level=1 -Zcranelift-single-pass-regalloc"; do
  P=$R/src/tools/rustc-perf/collector/compile-benchmarks/$c; rm -rf "$W/crate"; cp -r "$P" "$W/crate"; r=$(jq -r '.cargo_rustc_opts // ""' "$P/perf-config.json"); a=$(jq -r '.cargo_opts // ""' "$P/perf-config.json")
  # shellcheck disable=SC2086
  (cd "$W/crate" && env RUSTC="$X/bin/rustc" RUSTC_BOOTSTRAP=1 LLVM_PROFILE_FILE="$W/clif-raw/%8m.profraw" RUSTFLAGS="-Zunstable-options --jobs-frontend=8 -Zcomplete-units -Zcodegen-backend=cranelift $f" \
    CARGO_PROFILE_DEV_DEBUG=line-tables-only "$T/cargo" rustc -j4 --profile dev $a -- $r > "$W/last.log" 2>&1) || { echo "$c $f failed:"; tail -5 "$W/last.log"; exit 1; } >&2
done; done; rm -rf "$W/crate"
"$N/llvm-profdata" merge -o "$W/clif-new" "$W/clif-raw"; D=$W/clif-$(sha256sum "$W/clif-new" | cut -c1-12).profdata; mv "$W/clif-new" "$D"; rm -rf "$W/clif-raw"  # a new name, or Cargo would not see the change
"$N/llvm-profdata" show "$D" | grep -E "Total|Maximum"; n=$("$N/llvm-profdata" show "$D" | sed -n 's/^Total count: //p'); (( n > 1000000000 )) || { echo "the training has compiled nothing" >&2; exit 1; }
echo "$(date +%T) with the profile"; build use "$D"; so=$(ls "$X"/lib/rustlib/*/codegen-backends/librustc_codegen_cranelift*.so)
names() { sed 's/.*;//; s/\.llvm\..*//' | sort -u; }
"$N/llvm-nm" --defined-only "$so" | awk '$2 ~ /[tT]/ {print $3}' | names > "$W/in-clif"; all=$(wc -l < "$W/in-clif")
known=$("$N/llvm-profdata" show --all-functions "$D" | sed -n 's/^  \([^ ].*\):$/\1/p' | names | comm -12 - "$W/in-clif" | wc -l); echo "$known of $all functions of the backend are in the profile"
(( known * 2 > all )) || { echo "the profile does not fit the backend" >&2; exit 1; }
# rustc itself must not have been built again: that would have been without the checks of optimized.sh.
[ "$before" = "$(sha256sum "$X"/lib/librustc_driver-*.so)" ] || { echo "rustc itself has changed: run optimized.sh, then this again" >&2; exit 1; }
echo "$(date +%T) done"
