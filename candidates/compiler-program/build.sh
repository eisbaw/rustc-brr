#!/usr/bin/env bash
set -euo pipefail
version=$(python3 tools/control.py native)
common=(-O3 -std=c++17 -DGPU_COMPILER_PROGRAM "-DWHOLE_VERSION=\"${version%% *}\"")
mkdir -p runs/program
g++ "${common[@]}" -fno-strict-aliasing -pthread -x c++ candidates/compiler-program/library.cu \
    candidates/source-flat-cpu/worker.cpp -o runs/program/cpu
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo "${common[@]}" -Xcompiler -fno-strict-aliasing \
    candidates/compiler-program/library.cu candidates/whole-backend/worker.cu -o runs/program/gpu
g++ -std=c++17 -O3 -Wall -Wextra "-DWHOLE_VERSION=\"${version%% *}\"" candidates/whole-batch/client.cpp -o runs/program/whole-client
