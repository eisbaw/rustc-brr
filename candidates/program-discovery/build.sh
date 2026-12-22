#!/usr/bin/env bash
set -euo pipefail
version=$(python3 -B tools/control.py native)
mkdir -p runs/program-discovery
g++ -std=c++17 -O3 -Wall -Wextra -Werror -Icandidates \
    -DWHOLE_VERSION="\"${version%% *}\"" candidates/program-discovery/driver.cpp \
    -o runs/program-discovery/driver
