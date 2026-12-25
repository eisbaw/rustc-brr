# build.sh VARIANT SOURCE WORK OUT: builds one variant of our compiler. Start it with: nix run path:. -- VARIANT SOURCE WORK OUT
# SOURCE is a rustc tree with our patches. WORK has the profiles from ../interface-hash/optimized.sh and ../cranelift/train.sh, that is rustc.profdata and
# clif-*.profdata, and bin/ld.lld. STD is the compiler from there, whose standard library all variants get: the flags are for the compiler, not for the
# programs that it makes. CARGO_BIN is a directory with cargo, for the training. OUT gets the compiler.
# Everything that differs between variants comes from variants.nix.
usage() { echo "usage: build-rustc VARIANT SOURCE WORK OUT; variants: $(jq -r 'keys | join(" ")' "$VARIANTS")" >&2; exit 2; }
(( $# == 4 )) || usage
name=$1; R=$(realpath "$2"); W=$(realpath "$3"); O=$(realpath -m "$4"); unset RUSTC_WRAPPER
jq -e --arg n "$name" 'has($n)' "$VARIANTS" > /dev/null || usage
[ ! -e "$O" ] || { echo "$O exists" >&2; exit 1; }
newest=$(find "$W" -maxdepth 1 -name "clif-*.profdata" -printf "%T@ %p\n" | sort -n | tail -1 | cut -d" " -f2-)
for f in "${STD:?}/lib/rustlib" "${CARGO_BIN:?}/cargo" "$W/rustc.profdata" "$W/bin/ld.lld" "${newest:-$W/clif-*.profdata}"; do [ -e "$f" ] || { echo "missing: $f; see the top of build.sh" >&2; exit 1; }; done
get() { jq -r --arg n "$name" ".[\$n]$1" "$VARIANTS"; }
say() { echo "$(date +%T) $*"; }
J=$(get .jobs); export CARGO_BUILD_JOBS=$J; N=$O.new # becomes OUT only when all is done
T=$(uname -m)-unknown-linux-gnu; B=$R/build-variants; S=$B/host/stage2; L=$B/host/ci-llvm/bin; export PATH=$W/bin:$PATH
mapfile -t opts < <(get '.bootstrap | to_entries[] | "--set", "\(.key)=\(.value | tojson)"'); (( ${#opts[@]} > 10 ))

# x.py under a limit for the memory, because other programs on this machine need theirs
x() { systemd-run --user --scope -q -p MemoryMax="$(get .memory)" -p MemorySwapMax=0 "$R/x" build -j "$J" --stage 2 --build-dir "$B" "$@"; }
# All variants keep the relocations that BOLT needs, so that they differ in nothing else. They are not loaded into memory.
build() { # LOG ARGUMENTS...
  local log=$1; shift; (cd "$R" && x --enable-bolt-settings "${opts[@]}" "$@" compiler) > "$log" 2>&1 || { tail -30 "$log" >&2; return 1; }; }

# Copies a compiler and gives it the standard library. $1: from, $2: to
copy() {
  rm -rf "$2"; rsync -a --exclude=rustlib/src --exclude=rustlib/rustc-src --exclude="rustlib/$T/lib" "$1/" "$2/"
  cp -r "$(realpath "$STD")/lib/rustlib/$T/lib" "$2/lib/rustlib/$T/lib"; }

# Compiles the crates of rustc-perf, none of which is one of the four projects of the benchmark, the way a developer does. $1: rustc
train() {
  local P=$R/src/tools/rustc-perf/collector/compile-benchmarks c p r a
  local dev="-Zinterface-hash -Zstable-impl-numbers -Zparallel-metadata -Zearly-collection -Zmetadata-beside-lints -Zfast-exit -Zunstable-options --jobs-frontend=8"
  local setup="$dev -Zcomplete-units -Zcodegen-backend=cranelift -Zcranelift-single-pass-regalloc -Zcache-macros-of=serde_derive,clap_derive,async_trait,tokio_macros,thiserror_impl,strum_macros"
  for c in cargo-0.87.1 diesel-2.2.10 externs token-stream-stress match-stress tuple-stress bitmaps-3.2.1 serde-1.0.219-new-solver ctfe-stress-5; do
    rm -rf "$W/crate"; cp -r "$P/$c" "$W/crate"; r=$(jq -r '.cargo_rustc_opts // ""' "$P/$c/perf-config.json"); a=$(jq -r '.cargo_opts // ""' "$P/$c/perf-config.json")
    # shellcheck disable=SC2086
    run() { (cd "$W/crate" && env RUSTC="$1" RUSTC_BOOTSTRAP=1 RUSTFLAGS="$2" CARGO_PROFILE_DEV_DEBUG=line-tables-only "$CARGO_BIN/cargo" rustc -j4 $3 $a -- $r > "$W/last.log" 2>&1) || { echo "$c, $3 failed:"; tail -5 "$W/last.log"; return 1; } >&2; }
    run "$1" "$setup" "--profile dev"
    for p in "$W"/crate/*println*.patch "$W"/crate/*new-row*.patch; do [ -e "$p" ] || continue; (cd "$W/crate" && patch -s -p1 < "$p"); run "$1" "$setup" "--profile dev"; done
    run "$1" "$dev" "--profile dev"; run "$1" "$dev" "--profile check"; run "$1" "" "--release"
  done; rm -rf "$W/crate"
}

P=$W/rustc.profdata
if [ "$(get .profile)" = setup ]; then
  P=$W/rustc-setup.profdata
  [ -e "$P" ] || {
    say "compiler with counters"; rm -rf "$W/raw-setup"; mkdir "$W/raw-setup"; build "$W/counters.log" --rust-profile-generate="$W/raw-setup"
    say "training"; copy "$S" "$W/counters"; train "$W/counters/bin/rustc"; "$L/llvm-profdata" merge -o "$P" "$W/raw-setup"; rm -rf "$W/raw-setup" "$W/counters"; }
fi

while IFS='=' read -r k v; do export "$k=$v"; done < <(get '.env | to_entries[] | "\(.key)=\(.value)"')
RUSTFLAGS_NOT_BOOTSTRAP=$(get '.rustflags | join(" ")'); [ -z "$RUSTFLAGS_NOT_BOOTSTRAP" ] || export RUSTFLAGS_NOT_BOOTSTRAP
c=$(get '.cflags | join(" ")'); [ -z "$c" ] || export "CFLAGS_${T//-/_}=$c" "CXXFLAGS_${T//-/_}=$c"
[ "$(get .mimalloc)" = null ] || {
  M=$W/mimalloc-$name; rm -rf "$M"; mkdir -p "$M"; cp -r --no-preserve=mode "$MIMALLOC" "$M/source" # a path of its own: Cargo does not see it if only the content changes
  cmake -S "$M/source" -B "$M/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="$(get '.mimalloc | join(" ")')" -DMI_OVERRIDE=ON -DMI_BUILD_SHARED=OFF -DMI_BUILD_TESTS=OFF -DMI_BUILD_OBJECT=OFF > "$M/log"
  ninja -C "$M/build" >> "$M/log"; mv "$M/build/libmimalloc.a" "$M/"; export JEMALLOC_OVERRIDE=$M/libmimalloc.a; }

say "$name: building"
build "$W/$name.log" --rust-profile-use="$P" --set "pgo.cranelift.use=\"$newest\""

# LLVM ignores a function whose name is not in the profile. The names depend on some of the settings.
"$L/llvm-profdata" show --all-functions "$P" | sed -n 's/^  \([^ ].*\):$/\1/p' | sed 's/.*;//' | sort -u > "$W/in-profile-$name"
"$L/llvm-nm" --defined-only "$S"/lib/librustc_driver-*.so | awk '$2 ~ /[tT]/ {print $3}' | sed 's/\.llvm\..*//' | sort -u > "$W/in-rustc-$name"
known=$(comm -12 "$W/in-profile-$name" "$W/in-rustc-$name" | wc -l); all=$(wc -l < "$W/in-rustc-$name"); say "$known of $all functions are in the profile"
(( known * 2 > all )) || { echo "the profile does not fit" >&2; exit 1; }

copy "$S" "$N"; lib=$(basename "$N"/lib/librustc_driver-*.so)
if [ "$(get .bolt)" = true ]; then
  say "counting for BOLT"; copy "$S" "$W/counters"; rm -rf "$W/bolt"; mkdir "$W/bolt"
  llvm-bolt "$S/lib/$lib" -instrument --instrumentation-file="$W/bolt/prof" --instrumentation-file-append-pid -o "$W/counters/lib/$lib" > "$W/bolt.log" 2>&1
  train "$W/counters/bin/rustc"; merge-fdata -o "$W/bolt.fdata" "$W"/bolt/prof* >> "$W/bolt.log" 2>&1; say "ordering"
  # _init and _fini are put together from crti.o and crtn.o, but their symbols cover only the first piece. Moved without the second, _init runs on into the
  # next function and never returns. BOLT calls a local symbol x "x/1".
  llvm-bolt "$S/lib/$lib" -data "$W/bolt.fdata" -o "$N/lib/$lib" '-skip-funcs=_init(/.*)?,_fini(/.*)?,call_weak_fn(/.*)?' -reorder-blocks=ext-tsp -reorder-functions=cdsort \
    -split-functions -split-strategy=profile2 -split-all-cold -jump-tables=move -icf=all -dyno-stats >> "$W/bolt.log" 2>&1
  rm -rf "$W/counters" "$W/bolt" "$W/bolt.fdata"
fi

source=$(git -C "$R" rev-parse HEAD 2>/dev/null || echo unknown); changes=$(git -C "$R" diff HEAD 2>/dev/null | sha256sum | cut -c1-16) # files that Git does not know are not in it
jq --arg n "$name" --arg s "$source" --arg c "$changes" '.[$n] + {source: $s, changes: $c}' "$VARIANTS" > "$N/variant.json"
t=$(mktemp -d "$W/tmp.XXXX"); echo 'fn main() { println!("{}", (0..9).map(|x| x * x).sum::<u32>()) }' > "$t/t.rs"
for f in "" "-Zcodegen-backend=cranelift"; do RUSTC_BOOTSTRAP=1 "$N/bin/rustc" ${f:+"$f"} -o "$t/t" "$t/t.rs"; [ "$("$t/t")" = 204 ] || { echo "the compiler does not work $f" >&2; exit 1; }; done; rm -rf "$t"
MIMALLOC_VERBOSE=1 "$N/bin/rustc" -vV 2>&1 | grep -E "^v[0-9]|allow_thp" || echo "allocator: jemalloc"
mv "$N" "$O"; say "$name: done; $("$L/llvm-nm" "$O/bin/rustc" "$O/lib/$lib" | grep -cE " __aarch64_(cas|swp|ld)" || true) helper functions for atomic operations, MB:"; du -sm "$O" | cut -f1
