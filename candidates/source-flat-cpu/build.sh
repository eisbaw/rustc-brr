#!/usr/bin/env bash
set -euo pipefail
version=$(python3 tools/control.py native)
mkdir -p runs
g++ -std=c++17 -O3 -fno-strict-aliasing -pthread -Wall -Wno-missing-field-initializers \
    -DWHOLE_VERSION="\"${version%% *}\"" candidates/source-flat-cpu/worker.cpp -o runs/source-flat
