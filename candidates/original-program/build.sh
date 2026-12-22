#!/usr/bin/env bash
set -euo pipefail
bash candidates/compiler-program/build.sh --original
cd runs/original-program
sha256sum cpu gpu > workers.sha256
