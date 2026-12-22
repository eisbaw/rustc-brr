#!/usr/bin/env bash
set -euo pipefail
d=candidates/program-link; mkdir -p runs/program-link
g++ -x c++ -std=c++17 -Wall -Wextra -Werror -O3 "$d/worker.cu" -o runs/program-link/cpu
env PATH=/usr/local/cuda/bin:/usr/bin:/bin nvcc -ccbin /usr/bin/g++ -arch=sm_121 -std=c++17 -O3 --expt-relaxed-constexpr -lineinfo "$d/worker.cu" -o runs/program-link/gpu
