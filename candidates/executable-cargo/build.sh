#!/usr/bin/env bash
set -euo pipefail
version=$(python3 tools/control.py native)
mkdir -p runs
g++ -std=c++17 -O3 -Wall -Wextra -Werror -DWHOLE_VERSION="\"${version%% *}\"" candidates/executable-cargo/wrapper.cpp -o runs/executable-driver
