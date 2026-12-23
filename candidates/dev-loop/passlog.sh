#!/bin/bash
# RUSTC_WRAPPER: keep this process's pass times in their own file, out of Cargo's message cache.
f=$PASSLOG/$$.txt
s=$(date +%s%N); "$@" 2>"$f"; rc=$?; e=$(date +%s%N)
grep -v '^time:' "$f" >&2
echo "WALL $(( (e-s)/1000 )) $s $e $*" >> "$f"
exit $rc
