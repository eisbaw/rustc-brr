#!/usr/bin/env bash
set -euo pipefail
out=runs/graph-source
mkdir -p "$out"
# nvcc dependency files retain the CUDA headers as well as both compiler trees.
make -f candidates/graph-source/Makefile -j2 "$@"
