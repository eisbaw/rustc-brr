#!/usr/bin/env bash
set -euo pipefail
version=$(python3 tools/control.py native)
common=(-O3 -std=c++17 -DGPU_COMPILER_PROGRAM "-DWHOLE_VERSION=\"${version%% *}\"")
out=runs/program
cuda_flags=()
library=candidates/compiler-program/library.cu
if [[ ${1:-} == --original || ${1:-} == --graph || ${1:-} == --graph-streams || ${1:-} == --linked ]]; then
    out=runs/original-program
    library=candidates/original-program/library.cu
fi
if [[ ${1:-} == --linked ]]; then
    out=runs/program-linked
    common+=(-DGPU_COMPILER_PIE)
fi
if [[ ${1:-} == --graph || ${1:-} == --graph-streams ]]; then
    out=runs/graph-resident
    common+=(-DGPU_COMPILER_PIE -DGPU_GRAPH_XID)
    if [[ $1 == --graph-streams ]]; then
        out=runs/graph-streams
        # Both the lexer and the retained-object handoff must agree on stream 0.
        cuda_flags+=(--default-stream per-thread)
    fi
fi
mkdir -p "$out"
g++ "${common[@]}" -fno-strict-aliasing -pthread -x c++ "$library" \
    candidates/source-flat-cpu/worker.cpp -o "$out/cpu"
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo "${common[@]}" -Xcompiler -fno-strict-aliasing \
    "${cuda_flags[@]}" "$library" candidates/whole-backend/worker.cu -o "$out/gpu"
if [[ ${1:-} == --linked || ${1:-} == --graph || ${1:-} == --graph-streams ]]; then
    (cd "$out" && sha256sum cpu gpu > workers.sha256)
fi
