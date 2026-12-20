#!/usr/bin/env bash
set -euo pipefail
src=candidates/crate-batch
digest=$(python3 tools/control.py native)
if [[ ${1:-} == --version ]]; then
    echo "${digest%% *}"
    exit 0
fi
mkdir -p runs
version="-DBATCH_VERSION=\"${digest%% *}\""
g++ -std=c++17 -O3 -Wall -Wextra "$version" "$src/client.cpp" -o runs/batch-client
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo "$version" "$src/service.cu" -o runs/batchd
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo "$version" candidates/unit-streams/service.cu -o runs/streamd
