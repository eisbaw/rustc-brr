#!/bin/sh
set -eu
# Keep Cargo discovery, bench_input and the final link on pristine rustc.
if [ "${2-}" = --crate-name ]; then
    case ",$RUSTC_GPU_WHOLE," in
        *,"${3-}",*)
            shift
            exec "$PAIRED_RUSTC" "$@" --sysroot "$PAIRED_SYSROOT"
            ;;
    esac
fi
exec "$@"
