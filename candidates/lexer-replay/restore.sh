#!/usr/bin/env bash
# Run only in a clean clone on GX10. Reuse verified stage1 builds in the
# prepared workspace, keeping experiment inputs and outputs in this clone.
set -euo pipefail
cache=${LEXER_CACHE:-"$HOME/topics/rust_gpu_accel/runs"}
fork=candidates/resident-mir/rust
base=520023de9bc5a90231e54237a7d453f9ed5f9a13
test -z "$(git status --porcelain --untracked-files=all)"
test "$(realpath "$cache")" != "$(realpath -m runs)"
test "$(git -C "$cache/control/rust" rev-parse HEAD)" = "$base"
if [[ ! -e $fork/.git ]]; then
    git init -q "$fork"
    git -C "$fork" fetch --no-tags --depth=1 "$cache/control/rust" "$base:refs/remotes/upstream/base"
fi
git -C "$fork" bundle verify ../rust.bundle
just setup
test -z "$(git status --porcelain --untracked-files=all)"
mkdir -p runs/control
for file in build.json rust; do
    dest="runs/control/$file"
    if [[ ! -e "$dest" ]]; then
        ln -s "$cache/control/$file" "$dest"
    fi
    test "$dest" -ef "$cache/control/$file"
done
export LEXER_CACHE="$cache"
case "${1:-lexer}" in
    lexer) python3 -Bu candidates/lexer-replay/run.py ;;
    original) python3 -Bu candidates/lexer-original-cargo/run.py ;;
    lexer-fresh) python3 -Bu candidates/lexer-fresh/run.py ;;
    original-journey)
        just whole-worker original-program-worker
        python3 -Bu candidates/original-journey/run.py ;;
    program-linked)
        just whole-worker program-linked-worker program-link-worker
        python3 -Bu candidates/program-linked/run.py ;;
    program-discovery)
        just whole-worker program-linked-worker program-link-worker
        bash candidates/program-discovery/build.sh
        python3 -Bu candidates/program-discovery/run.py ;;
    graph-replay|lexer-session|graph-bulk)
        candidate=$1
        shift
        just whole-worker >runs/whole-build.log 2>&1 & whole=$!
        just graph-resident-worker >runs/resident-build.log 2>&1 & resident=$!
        if [[ $candidate == graph-replay && " $* " != *" --baseline-only "* ]]; then
            just graph-codegen-worker >runs/codegen-build.log 2>&1 & codegen=$!
        fi
        if [[ $candidate == graph-bulk ]]; then
            just lexer-cohort-worker >runs/slots-build.log 2>&1 & slots=$!
            just lexer-dataflow-worker >runs/dataflow-build.log 2>&1 & dataflow=$!
        fi
        failed=0
        for pid in "$whole" "$resident" ${codegen:+"$codegen"} ${slots:+"$slots"} ${dataflow:+"$dataflow"}; do
            wait "$pid" || failed=1
        done
        if (( failed )); then tail -n 40 runs/*-build.log; exit 1; fi
        bash candidates/program-discovery/build.sh
        python3 -Bu "candidates/$candidate/run.py" "$@" ;;
    graph-journey)
        just whole-worker graph-resident-worker program-linked-worker program-link-worker
        if ! bash candidates/program-discovery/build.sh; then
            export GRAPH_DISCOVERY_BUILD_FAILED=1
        fi
        python3 -Bu candidates/graph-journey/run.py ;;
    compiler)
        just whole-worker program-worker
        python3 -Bu candidates/compiler-replay/run.py --clean ;;
    *) exit 2 ;;
esac
