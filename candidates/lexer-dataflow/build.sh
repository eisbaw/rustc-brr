#!/usr/bin/env bash
# Keep the stream scheduler, allocator, other Cargo units and flags identical.
set -euo pipefail
bash candidates/lexer-cohort/build.sh --dataflow
