#!/usr/bin/env bash
set -euo pipefail
src=candidates/crate-batch
digest=$(sha256sum "$src"/{service.cu,protocol.hpp,client.cpp,build.sh} candidates/resident-mir/*.hpp | sha256sum)
if [[ ${1:-} == --version ]]; then
    echo "${digest%% *}"
    exit 0
fi
mkdir -p runs
version="-DBATCH_VERSION=\"${digest%% *}\""
g++ -std=c++17 -O3 -Wall -Wextra "$version" "$src/client.cpp" -o runs/batch-client
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo "$version" "$src/service.cu" -o runs/batchd
