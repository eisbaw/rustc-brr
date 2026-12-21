#!/usr/bin/env bash
# Keep the IPC protocol unchanged and reject mismatched client/server pairs.
set -euo pipefail
version=$(python3 tools/control.py native)
digest=$(printf 'GPU7_NATIVE_QUALITY=1:%s' "$version" | sha256sum)
flags=(-DGPU7_NATIVE_QUALITY=1 -DWHOLE_VERSION="\"${digest%% *}\"" -std=c++17 -O3)
mkdir -p runs
g++ "${flags[@]}" -fno-strict-aliasing -pthread -Wall -Wno-missing-field-initializers \
    candidates/source-flat-cpu/worker.cpp -o runs/quality-cpu
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
g++ "${flags[@]}" -Wall -Wextra candidates/whole-batch/client.cpp -o runs/quality-client
nvcc "${flags[@]}" -ccbin /usr/bin/g++ -arch=sm_121 -lineinfo \
    candidates/whole-backend/worker.cu -o runs/quality-gpu
