#!/bin/bash
# Keep Cargo's jobserver descriptors open. Use the fork only for the subject.
set -euo pipefail
stock=$1
shift
[[ $stock == "$HIR_STOCK" ]] || { echo "unexpected stock compiler $stock" >&2; exit 1; }
args=("$@")
name=
build=
while (( $# )); do
    case "$1" in
        --crate-name) name=$2 ;;
        --out-dir) build=1 ;;
    esac
    shift
done
if [[ -z $build ]]; then
    exec "$stock" "${args[@]}"
fi
cmd=("$stock")
if [[ $name == subject ]]; then
    cmd=("$HIR_FORK")
    args+=(--sysroot "$HIR_SYSROOT")
    if [[ $HIR_FAULT == missed ]]; then
        unset RUSTC_GPU_SOURCE_RLIB
    fi
fi
# Exclusive records let the harness reject duplicate or missing invocations.
set -C
printf '%s\0' "${cmd[@]}" "${args[@]}" >"$HIR_ATTEMPT/$name.dispatch"
exec "${cmd[@]}" "${args[@]}"
