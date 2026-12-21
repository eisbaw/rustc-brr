#!/usr/bin/env bash
set -euo pipefail
version=$(python3 tools/control.py native)
mkdir -p runs
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo -DWHOLE_VERSION="\"${version%% *}\"" candidates/whole-backend/worker.cu -o runs/whole
g++ -std=c++17 -O3 -Wall -Wextra -DWHOLE_VERSION="\"${version%% *}\"" candidates/whole-batch/client.cpp -o runs/whole-client
