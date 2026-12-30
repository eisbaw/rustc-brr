#!/usr/bin/env bash
# All tests of rustc-brr, with the flags of brr: tests.sh OUT CARGO. OUT is what build.sh has made, CARGO an ordinary Cargo, as the wrapper has to work with that, too.
# About half an hour; prints a line for each. Needs mold in PATH.
set -euo pipefail
o=$(realpath "$1"); c=$(realpath "$2"); r=$o/rustc/bin/rustc; h=$o/cargo; w=$o/wrapper
cd "$(dirname "$0")"; d=$(mktemp -d); trap 'kill $(jobs -p) 2> /dev/null || true; rm -rf "$d"' EXIT; mkdir "$d"/{a,b,c,d,e,f}
unset ONLY TIMES CARGO_ARGS TESTDIR BRR_BACKEND  # these would leave out a part
L=-Clink-arg=-fuse-ld=mold; FLAGS="$L $("$o/brr" --flags)"; LLVM="$L $(BRR_BACKEND=llvm "$o/brr" --flags)"; export FLAGS
run() { n=$1; shift; { "$@" > "$d/$n" 2>&1 && echo "$n: $(tail -1 "$d/$n")"; } || { echo "$n FAILED"; tail -40 "$d/$n"; return 1; }; }
all=()
run hashes python3 hashes.py "$r" & all+=($!)
run hashes-early python3 hashes.py "$r" -e & all+=($!)
TESTDIR=$d/a run edits python3 edits.py "$r" "$c" "$w" & all+=($!)
TESTDIR=$d/b CARGO_ARGS="-Zheadstart -Zearly-start" run edits-early python3 edits.py "$r" "$h" "$w" & all+=($!)
TESTDIR=$d/c run holes python3 holes.py "$r" "$c" "$w" & all+=($!)
TESTDIR=$d/d CARGO_ARGS="-Zheadstart -Zearly-start" run holes-early python3 holes.py "$r" "$h" "$w" & all+=($!)
bad=0; TESTDIR=$d run killed python3 killed.py "$w" || bad=1
TESTDIR=$d run commands python3 commands.py "$o" || bad=1
for p in "${all[@]}"; do wait "$p" || bad=1
done
# Programs that are only linked again have other object files with LLVM.
ONLY=link: FLAGS=$LLVM CARGO_ARGS="-Zheadstart -Zearly-start" TESTDIR=$d/e run links-llvm python3 holes.py "$r" "$h" "$w" & a=$!
ONLY=link: FLAGS=$LLVM TESTDIR=$d/f run links-llvm-cargo python3 holes.py "$r" "$c" "$w" || bad=1
wait $a || bad=1
run ends python3 ends.py "$r" "$("$o/brr" --flags) -Zearly-metadata" 30 || bad=1
TESTDIR=$d run order python3 order.py "$h" "$r" || bad=1
TESTDIR=$d CARGO_ARGS="-Zheadstart -Zearly-start" run order-early python3 order.py "$h" "$r" || bad=1
TESTDIR=$d run ahead python3 ahead.py "$r" "$c" || bad=1
TESTDIR=$d CARGO_ARGS="-Zheadstart -Zearly-start" run ahead-early python3 ahead.py "$r" "$h" || bad=1
TESTDIR=$d run times python3 times.py "$r" "$c" "$w" || bad=1
TESTDIR=$d CARGO_ARGS="-Zheadstart -Zearly-start" run times-early python3 times.py "$r" "$h" "$w" || bad=1
TESTDIR=$d run histories python3 histories.py "$r" || bad=1
TESTDIR=$d run early python3 early.py "$h" "$r" || bad=1
TESTDIR=$d WRAPPER=$w run early-wrapper python3 early.py "$h" "$r" || bad=1
TESTDIR=$d CARGO_ARGS="-Zheadstart -Zearly-start" run others python3 others.py "$r" "$h" "$w" || bad=1
TESTDIR=$d FLAGS=$LLVM run others-llvm python3 others.py "$r" "$c" "$w" || bad=1
TESTDIR=$d run numbers python3 numbers.py "$r" || bad=1
TESTDIR=$d run fuzz python3 fuzz.py "$r" || bad=1
TESTDIR=$d run sections python3 sections.py "$r" "$c" "$w" || bad=1
TESTDIR=$d CARGO_ARGS="-Zheadstart -Zearly-start" run sections-early python3 sections.py "$r" "$h" "$w" || bad=1
TESTDIR=$d run profiles python3 profiles.py "$o" || bad=1
TESTDIR=$d run dylib python3 dylib.py "$o" || bad=1
TESTDIR=$d run everyday python3 everyday.py "$o" "$c" || bad=1
run huge python3 huge.py "$r" || bad=1
TESTDIR=$d run memory python3 memory.py "$r" || bad=1
TESTDIR=$d run fork python3 fork.py "$r" || bad=1
TESTDIR=$d run pool python3 pool.py "$h" "$r" || bad=1
TESTDIR=$d run programs python3 programs.py "$r" || bad=1
TESTDIR=$d run personality python3 personality.py "$r" || bad=1
TESTDIR=$d run threads python3 threads.py "$r" || bad=1
TESTDIR=$d run modules python3 modules.py "$r" || bad=1
TESTDIR=$d run slots python3 slots.py "$r" || bad=1
TESTDIR=$d run ccompiler python3 ccompiler.py "$o" || bad=1
TESTDIR=$d run random-c python3 random_c.py "$o/brr-cc" 200 || bad=1
TESTDIR=$d run realc python3 realc.py "$o" || bad=1
TESTDIR=$d run scripts python3 scripts.py "$h" "$r" || bad=1
TESTDIR=$d run clibs python3 clibs.py "$h" "$r" || bad=1
TESTDIR=$d run make python3 make.py "$o" || bad=1
TESTDIR=$d run random-errors python3 random_errors.py "$h" "$r" 20 100 || bad=1
TESTDIR=$d run random-use python3 random_use.py "$o" 12 || bad=1
TESTDIR=$d run failing python3 failing.py "$h" "$r" || bad=1
TESTDIR=$d run failing-brr python3 failing.py "$o/brr" || bad=1
TESTDIR=$d run mirlints python3 mirlints.py "$r" || bad=1
TESTDIR=$d run same python3 same.py "$r" || bad=1
exit $bad
