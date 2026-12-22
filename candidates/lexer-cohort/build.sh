#!/usr/bin/env bash
# Pin the cohort-aware GPU server and its IPC client separately from graph-resident.
set -euo pipefail
variant=lexer-cohort
specialize=()
if [[ $# == 1 && $1 == --dataflow ]]; then
    variant=lexer-dataflow
    specialize=(-DGPU_LEXER_DATAFLOW)
elif [[ $# != 0 ]]; then
    echo "expected no arguments or --dataflow" >&2
    exit 2
fi
out=runs/$variant
mkdir -p "$out"
native=$(python3 tools/control.py native)
version=$(printf '%s/%s' "$variant" "$native" | sha256sum)
flags=("${specialize[@]}" -O3 -std=c++17 -DGPU_COMPILER_PROGRAM -DGPU_COMPILER_PIE -DGPU_GRAPH_XID
       -DGPU_LEXER_COHORT "-DWHOLE_VERSION=\"${version%% *}\"")
g++ "${flags[@]}" candidates/whole-batch/client.cpp -o "$out/client"
PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo "${flags[@]}" \
    --default-stream per-thread -Xcompiler -fno-strict-aliasing \
    candidates/lexer-cohort/library.cu candidates/whole-backend/worker.cu -o "$out/gpu"
(cd "$out" && sha256sum gpu client > workers.sha256)
