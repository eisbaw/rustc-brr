#!/usr/bin/env bash
set -euo pipefail
out=runs/program-hot
mkdir -p "$out"
version=$(python3 tools/control.py native)
for mode in base hot; do
    flags=(-std=c++17 -O3)
    if [[ $mode == hot ]]; then
        flags+=(-DGPU7_NATIVE_QUALITY=1 -DGPU7_HOT=1)
    fi
    digest=$(printf 'program-hot/%s/%s' "$mode" "$version" | sha256sum)
    flags+=("-DWHOLE_VERSION=\"${digest%% *}\"")
    g++ "${flags[@]}" -fno-strict-aliasing -pthread candidates/source-flat-cpu/worker.cpp -o "$out/$mode-cpu"
    g++ "${flags[@]}" candidates/whole-batch/client.cpp -o "$out/$mode-client"
    env PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 \
        -lineinfo "${flags[@]}" candidates/whole-backend/worker.cu -o "$out/$mode-gpu"
done
