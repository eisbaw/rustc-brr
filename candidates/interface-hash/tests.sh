#!/usr/bin/env bash
# All tests, six of them side by side: tests.sh RUSTC CARGO HEADSTART_CARGO CUTOFF. Half an hour; prints a line for each.
# MORE replaces the flags below. Those that do things at the same time only have an effect with several frontend threads.
set -euo pipefail
cd "$(dirname "$0")"; d=$(mktemp -d); trap 'kill $(jobs -p) 2> /dev/null || true; rm -rf "$d"' EXIT; mkdir "$d/a" "$d/b" "$d/c" "$d/d"
unset ONLY TIMES CARGO_ARGS TESTDIR  # these would leave out a part
BESIDE="-Zparallel-metadata -Zearly-collection -Zmetadata-beside-lints -Zfast-exit"
export FLAGS="-Zstable-impl-numbers ${MORE-$BESIDE -Zcache-macros-of=b -Zunstable-options --jobs-frontend=8}"
run() { n=$1; shift; { "$@" > "$d/$n" 2>&1 && echo "$n: $(tail -1 "$d/$n")"; } || { echo "$n FAILED"; tail -40 "$d/$n"; return 1; }; }
run hashes python3 hashes.py "$1" & a=$!
run hashes-early python3 hashes.py "$1" -e & b=$!
TESTDIR=$d/a run edits python3 edits.py "$1" "$2" "$4" & c=$!
TESTDIR=$d/b CARGO_ARGS=-Zheadstart run edits-early python3 edits.py "$1" "$3" "$4" & e=$!
TESTDIR=$d/c run holes python3 holes.py "$1" "$2" "$4" & f=$!
TESTDIR=$d/d CARGO_ARGS=-Zheadstart run holes-early python3 holes.py "$1" "$3" "$4" & g=$!
bad=0; TESTDIR=$d run killed python3 killed.py "$4" || bad=1
for p in $a $b $c $e $f $g; do wait $p || bad=1; done
run ends python3 ends.py "$1" "-Zinterface-hash -Zstable-impl-numbers $BESIDE -Zearly-metadata" 30 || bad=1
FLAGS=-Zstable-impl-numbers TESTDIR=$d run reuse python3 reuse.py "$1" "$2" || bad=1; exit $bad
