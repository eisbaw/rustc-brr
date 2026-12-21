#!/usr/bin/env bash
set -euo pipefail
mkdir -p runs
version=$(python3 tools/control.py native)
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo -DWHOLE_VERSION="\"${version%% *}\"" candidates/performance-screen/screen.cu -o runs/performance-screen
