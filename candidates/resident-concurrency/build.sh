#!/usr/bin/env bash
set -euo pipefail
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
mkdir -p runs/resident-concurrency
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 --fmad=false -lineinfo \
    candidates/resident-concurrency/probe.cu runs/resident-rustc/image.o \
    -o runs/resident-concurrency/probe
