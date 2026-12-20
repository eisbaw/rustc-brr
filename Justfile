# Run recipes inside nix-shell.
fork := "candidates/resident-mir/rust"

# List available commands.
default:
    @just --list

# Fetch the Rust revision recorded by this checkout.
[group('compiler')]
setup:
    git submodule update --init --depth 1 -- {{fork}}

# Build the incremental stage 1 development compiler and its standard library.
[group('compiler')]
build:
    cd {{fork}} && python3 x.py build --config ../dev.toml --stage 1 compiler/rustc library/std

# Check the fork without producing a complete compiler.
[group('compiler')]
check:
    cd {{fork}} && python3 x.py check --config ../dev.toml compiler/rustc

# Compile, link and execute a native Rust fixture with the selected compiler.
[group('test')]
e2e:
    python3 tools/smoke.py

# Fetch pinned workload dependencies before entering offline measurement mode.
[group('benchmarks')]
prepare:
    python3 tools/corpus.py prepare

# Validate clean, no-op and edited builds of the frozen corpus offline.
[group('benchmarks')]
corpus:
    python3 tools/corpus.py verify

# Copy research files and fork sources into the prepared GX10 workspace.
[group('remote')]
sync:
    bash tools/sync.sh
