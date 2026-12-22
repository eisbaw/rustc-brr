#!/usr/bin/env bash
set -euo pipefail
version=$(python3 tools/control.py native)
common=(-O3 -std=c++17 -DGPU_COMPILER_PROGRAM "-DWHOLE_VERSION=\"${version%% *}\"")
out=runs/program
library=candidates/compiler-program/library.cu
if [[ ${1:-} == --original ]]; then
    out=runs/original-program
    library=candidates/original-program/library.cu
fi
mkdir -p "$out"
g++ "${common[@]}" -fno-strict-aliasing -pthread -x c++ "$library" \
    candidates/source-flat-cpu/worker.cpp -o "$out/cpu"
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo "${common[@]}" -Xcompiler -fno-strict-aliasing \
    "$library" candidates/whole-backend/worker.cu -o "$out/gpu"
