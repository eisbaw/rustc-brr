#!/usr/bin/env bash
set -euo pipefail
mkdir -p runs
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 -lineinfo candidates/analysis-layout/replay.cu -o runs/analysis-layout
