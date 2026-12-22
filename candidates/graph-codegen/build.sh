#!/usr/bin/env bash
set -euo pipefail
out=runs/graph-codegen
mkdir -p "$out"
native=$(python3 tools/control.py native)
version=$(printf 'graph-codegen/%s' "$native" | sha256sum)
flags=(-O3 -std=c++17 -DGPU_COMPILER_PROGRAM -DGPU_COMPILER_PIE -DGPU_GRAPH_XID
       -DGPU7_HOT -DGPU7_NATIVE_QUALITY -DGPU_GRAPH_CODEGEN "-DWHOLE_VERSION=\"${version%% *}\"")
library=candidates/original-program/library.cu
g++ "${flags[@]}" -fno-strict-aliasing -pthread -x c++ "$library" candidates/source-flat-cpu/worker.cpp -o "$out/cpu"
g++ "${flags[@]}" candidates/whole-batch/client.cpp -o "$out/client"
PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo "${flags[@]}" \
    -Xcompiler -fno-strict-aliasing "$library" candidates/whole-backend/worker.cu -o "$out/gpu"
(cd "$out" && sha256sum cpu gpu client > workers.sha256)
