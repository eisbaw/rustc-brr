#!/usr/bin/env bash
# Pin the cohort-aware GPU server and its IPC client separately from graph-resident.
set -euo pipefail
out=runs/lexer-cohort
mkdir -p "$out"
native=$(python3 tools/control.py native)
version=$(printf 'lexer-cohort/%s' "$native" | sha256sum)
flags=(-O3 -std=c++17 -DGPU_COMPILER_PROGRAM -DGPU_COMPILER_PIE -DGPU_GRAPH_XID
       -DGPU_LEXER_COHORT "-DWHOLE_VERSION=\"${version%% *}\"")
g++ "${flags[@]}" candidates/whole-batch/client.cpp -o "$out/client"
PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo "${flags[@]}" \
    --default-stream per-thread -Xcompiler -fno-strict-aliasing \
    candidates/lexer-cohort/library.cu candidates/whole-backend/worker.cu -o "$out/gpu"
(cd "$out" && sha256sum gpu client > workers.sha256)
