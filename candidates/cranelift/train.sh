#!/usr/bin/env bash
# train.sh BENCH: gives the Cranelift backend of our optimized compiler a profile. Builds it with counters, compiles crates of rustc-perf with it (none
# of them is in the benchmark), and builds it again with the profile. Needs bootstrap-pgo.patch, and that pgo.sh in BENCH has run.
set -euo pipefail
# shellcheck source=/dev/null
B=$(realpath "$1"); source <(sed -n "/^B=/p;/^unset/p;/^opts=/,/^  --set.*)$/p" "$B/pgo.sh"); export PATH=$W/bin:$PATH
opts+=(--set build.profiler=true --rust-profile-use="$W/rustc.profdata" --set 'rust.codegen-backends=["llvm","cranelift"]'); X=$R/build-pgo/host/stage2; N=$R/build-pgo/host/ci-llvm/bin
build() { (cd "$R" && ./x build --stage 2 compiler library --build-dir build-pgo "${opts[@]}" --set "pgo.cranelift.$1=\"$2\"") > "$W/clif-$1.log" 2>&1 || { tail -30 "$W/clif-$1.log"; exit 1; }; }
rm -rf "$W/clif-raw"; mkdir "$W/clif-raw"; echo "$(date +%T) with counters"; build generate "$W/clif-raw"
echo "$(date +%T) training"
for c in cargo-0.87.1 diesel-2.2.10 serde-1.0.219-new-solver bitmaps-3.2.1 match-stress tuple-stress; do for f in "" "-Zcranelift-single-pass-regalloc" "-Copt-level=1 -Zcranelift-single-pass-regalloc"; do
  P=$R/src/tools/rustc-perf/collector/compile-benchmarks/$c; rm -rf "$W/crate"; cp -r "$P" "$W/crate"; r=$(jq -r '.cargo_rustc_opts // ""' "$P/perf-config.json"); a=$(jq -r '.cargo_opts // ""' "$P/perf-config.json")
  (cd "$W/crate" && env RUSTC="$X/bin/rustc" RUSTC_BOOTSTRAP=1 LLVM_PROFILE_FILE="$W/clif-raw/%8m.profraw" RUSTFLAGS="-Zunstable-options --jobs-frontend=8 -Zcomplete-units -Zcodegen-backend=cranelift $f" \
    CARGO_PROFILE_DEV_DEBUG=line-tables-only "$T/cargo" rustc -j4 --profile dev $a -- $r > "$W/last.log" 2>&1) || echo "warning: $c $f: $(grep -m1 ^error "$W/last.log")"
done; done; rm -rf "$W/crate"
"$N/llvm-profdata" merge -o "$W/clif-new" "$W/clif-raw"; D=$W/clif-$(sha256sum "$W/clif-new" | cut -c1-12).profdata; mv "$W/clif-new" "$D"; rm -rf "$W/clif-raw"  # a new name, or Cargo would not see the change
"$N/llvm-profdata" show "$D" | grep -E "Total|Maximum"; n=$("$N/llvm-profdata" show "$D" | sed -n 's/^Total count: //p'); (( n > 1000000000 )) || { echo "the training has compiled nothing"; exit 1; }
echo "$(date +%T) with the profile"; build use "$D"; so=$(ls "$X"/lib/rustlib/*/codegen-backends/librustc_codegen_cranelift*.so)
names() { sed 's/.*;//; s/\.llvm\..*//' | sort -u; }
comm -12 <("$N/llvm-profdata" show --all-functions "$D" | sed -n 's/^  \([^ ].*\):$/\1/p' | names) <("$N/llvm-nm" --defined-only "$so" | awk '$2 ~ /[tT]/ {print $3}' | names) | wc -l | sed 's/$/ functions of the backend are in the profile, of/'
"$N/llvm-nm" --defined-only "$so" | awk '$2 ~ /[tT]/ {print $3}' | names | wc -l; echo "$(date +%T) done"
