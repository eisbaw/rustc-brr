#!/usr/bin/env bash
set -euo pipefail
fork="$PWD/candidates/resident-mir/rust"
src="$PWD/candidates/resident-rustc"
base="$PWD/runs/resident-rustc"
stage="$fork/build/host/stage0"
test -x "$stage/bin/rustc" || { echo "bootstrap stage0 first (just build)" >&2; exit 1; }
test -z "$(git -C "$fork" status --porcelain --untracked-files=no)"
git -C "$fork" rev-parse HEAD
export PATH="$stage/bin:$PATH"
mkdir -p "$base"/src
cd "$base"
file=rust-std-beta-wasm32-wasip1
if [ ! -e std.tar.xz ]; then
    curl -fsSL --retry 3 "https://static.rust-lang.org/dist/2026-11-10/$file.tar.xz" -o std.tar.xz
fi
echo '567c10b384fd4afe058dcbfb7130295f7fb1300d6d7908ce4505f133153cac57  std.tar.xz'|sha256sum -c
tar xf std.tar.xz
sys="$base/$file/rust-std-wasm32-wasip1"
cat > Cargo.toml <<MANIFEST
[package]
name = "resident"
edition = "2024"
version = "0.1.0"
[dependencies]
rustc_driver_impl = {path = "$fork/compiler/rustc_driver_impl"}
[profile.release]
opt-level = 1
incremental = true
codegen-units = 32
panic = "abort"
MANIFEST
echo 'fn main() -> std::process::ExitCode { rustc_driver_impl::main() }' >main.rs
cmp -s main.rs src/main.rs || cp main.rs src/main.rs
cp "$src/Cargo.lock" .
export RUSTC_BOOTSTRAP=1 CFG_RELEASE=1.103.0-dev CFG_RELEASE_CHANNEL=dev CFG_VERSION="1.103.0-dev (520023de9 2026-12-20)" CFG_COMPILER_HOST_TRIPLE=aarch64-unknown-linux-gnu RUSTC_INSTALL_BINDIR=bin
export CARGO_TARGET_WASM32_WASIP1_RUSTFLAGS="--cfg bootstrap --sysroot=$sys -Clink-arg=-zstack-size=33554432"
cargo build --locked --target wasm32-wasip1 --release -j8

# The independent reference also validates the module before it is embedded
# in both launchers. The wheel is a development tool, never a guest callback.
wheel=wasmtime-40.0.0-py3-none-manylinux2014_aarch64.whl
if [[ ! -e "$wheel" ]]; then
    /usr/bin/python3 -m pip download --only-binary=:all: --no-deps wasmtime==40.0.0
fi
echo "3e711b1049ac95f5f34c945b827311c5d382236af5e535a880a26b8861e85aae  $wheel" | sha256sum -c
/usr/bin/python3 -m pip install --upgrade --no-index --no-deps --target="$base/engine" "$wheel"
cp target/wasm32-wasip1/release/resident.wasm .
PYTHONPATH=engine /usr/bin/python3 -c 'import wasmtime as w; w.Module.validate(w.Engine(),open("resident.wasm","rb").read())'
export PATH=/usr/local/cuda/bin:/usr/bin:/bin
ld -r -b binary resident.wasm -o image.o
objcopy --rename-section .data=.rodata,alloc,load,readonly,data,contents image.o
nvcc -ccbin /usr/bin/g++ -arch=sm_121 -O3 -std=c++17 --fmad=false -lineinfo "$src/run.cu" "$src/native.cu" image.o -o gpu
g++ -std=c++17 -O3 -ffp-contract=off -x c++ "$src/run.cu" -x none image.o -o cpu
sha256sum resident.wasm gpu cpu | tee launchers.sha256
