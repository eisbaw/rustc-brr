# rustc's own tests on gx10: sources, the unpatched compiler of the same commit with the source of its library, and compiletest. Then ui.py runs them with any compiler, and
# ui-why.py says what fails only there. The folders in these scripts are those of our machine and have to be changed for another one. Compilers to compare are copies with the same mirror(), as messages show the source of the library.
set -e; B=~/topics/brr; mkdir -p $B/ui; cd $B/ui
[ -d rustc ] || git clone -q --shared --no-checkout $B/headstart/rustc rustc; cd rustc; git checkout -q 6006fd03947bd7b04ae5cb5f7f9bb66b44dc8c6e; git status --short | wc -l; find tests/ui -name "*.rs" | wc -l
# the compilers with the source of the library, which messages show
mirror() { [ -d $B/ui/$1 ] && return; mkdir $B/ui/$1; cp -al $2/. $B/ui/$1/; mkdir -p $B/ui/$1/lib/rustlib/src; [ -e $B/ui/$1/lib/rustlib/src/rust ] || ln -s $B/ui/rustc $B/ui/$1/lib/rustlib/src/rust; }
[ -e library/backtrace/src ] || cp -r $B/headstart/rustc/library/backtrace library/; mirror base ~/topics/rustbench/base; for c in base; do $B/ui/$c/bin/rustc --print sysroot; done
cat > bootstrap.toml <<T
change-id = "ignore"
[build]
rustc = "$B/ui/base/bin/rustc"
cargo = "$HOME/topics/rustbench/1.100.0/bin/cargo"
compiletest-allow-stage0 = true
submodules = false
build-dir = "$B/ui/build"
locked-deps = true
[rust]
download-rustc = false
[llvm]
download-ci-llvm = false
[target.aarch64-unknown-linux-gnu]
llvm-config = "$B/headstart/rustc/build/host/ci-llvm/bin/llvm-config"
T
ls ~/topics/rustbench/1.100.0/bin
export CARGO_HOME=$B/ui/cargo-home
time timeout 500 python3 x.py test tests/ui/borrowck --stage 0 -v > $B/ui/first.log 2>&1 || true; tail -30 $B/ui/first.log | cut -c1-300
