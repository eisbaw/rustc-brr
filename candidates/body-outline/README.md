# Function bodies compiled outside rustc

`wrapper.cpp` is a `RUSTC_WRAPPER`. It gives rustc a copy of the crate with
large straight-line integer bodies replaced by calls, while `worker.cu`
lexes, checks and compiles the untouched source to an AArch64 object. Nothing
is published before the worker accepts every replaced body. Otherwise the
original rustc command runs. The same worker source builds with nvcc for CUDA
and with g++ as the flat CPU control.

On GX10, `crate.py` times clean release builds of the unmodified
[fiat-crypto](https://crates.io/crates/fiat-crypto) 0.3.0 crate and compares
errors for altered sources. `probe.py` runs a worker alone. `consumer.py`
writes a program that calls every function and prints checksums. `scale.py` compares
CUDA with the CPU control on growing copies of the crate.

## What it shows

The large gain over stock rustc on this crate comes from the restricted
compiler. The CPU control is as fast as CUDA, so this is no evidence for a GPU
advantage. The crate suits it unusually well: branch-free integer code.

With several copies of the crate, CUDA overtakes all CPU cores once startup is
left out. A cold GPU lost at every size measured (`hyp search overtakes`).

## Limits

* Release library builds only. Everything else runs stock rustc unchanged.
* Replaced functions fail with an error in const evaluation. Rebuild with
  `BODY_WORKER_OFF=1`.
* No debug information or unwind tables for replaced functions.
* The generated code is slower than LLVM's for byte conversions.
