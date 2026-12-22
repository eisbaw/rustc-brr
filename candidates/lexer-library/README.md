# Whole lexer library for a stock Rust consumer

Run `nix-shell --run 'just lexer-library'` on GX10 after preparing the
[release pair](../typed-declarations/). The [driver](run.py) records
the run directory and machine-readable commands, digests and results.
This experiment targets the exact rustc revision, unicode-xid identity,
rustc_lexer 0.1.0 declarations, AArch64 layouts and unwind profile. It
assumes a trusted local user and compiler workspace.

## Where the compiler runs

* The fork parses, expands and resolves on CPU. The resolved input also
  needs a small inventory of external declarations from the sysroot. The
  typed control runs local type inference on CPU before upload.
* One CUDA submission transfers a QIN4 or QIN5 packet. The [resolved
  checker](../lexer-resolved/) and the [whole-module backend](../lexer-module/)
  handle 67 roots, including their nested closures. The latter uses
  [stored and temporary loan flow](../lexer-loans/) and limited move checks. It cannot solve
  general Rust lifetimes, traits or drop obligations. The diagnostic
  replay using stock region facts runs separately.
* [Publication](publication.cuh) adds 37 Rust ABI symbols for the
  exported methods and callback entries to the 71-function object.
  Two Eq obligations and a constant have no executable body. The GPU
  writes relocations and unwind tables and binds the terminal object
  to the packet. Its checksums detect accidental mismatches in trusted
  runs. The only device result is the sealed object buffer.
* The [host publisher](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library/lexer.rs)
  reparses and resolves declarations, reconstructs the opaque iterator
  and closure types, and supplies four [generic forwarding MIR bodies](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library/callback.rs)
  to the stock metadata encoder. These pass erased callback state and
  an instance-specific function pointer to device-generated code.
  This hand-authored mapping depends on the pinned signatures. It
  does not reproduce the original generic MIR, allocation inventory
  or monomorphization graph. The CPU writes rmeta and the archive.
* Stock rustc specializes calls in the independent consumer. Stock
  rustc builds the other three Cargo units and the CPU links. Only
  the lexer is eligible in this graph. There is no multi-crate GPU
  parallelism in this measurement.

## Controls

The driver compares CPU and CUDA objects within each policy and code
bytes across policies. It checks metadata-only and combined requests,
negative lifetime cases, generic MIR removal, corrupted and exchanged
replies, provider guards and actual archive execution. The fresh Cargo
consumer disables MIR optimizations solely to trace the imported generic
instances. Its execution and link probes are separate from timing.

The [journey](journey.py) randomizes paired release builds of the frozen
compiler program with empty targets. It excludes one warmup, measures
three pairs, then checks path dependency edits, public visibility failure,
repair, no-op, failures and live recovery. Keep setup, dependency pinning,
native worker service time and full Cargo time distinct. Use the
[quality variant](../lexer-quality/) for register forwarding.

After either run, use `just lexer-library-audit runs/<run-directory>`
in the same GX10 Nix shell. The [audit](../lexer-audit/run.py) verifies
the original compiler and workers, rebuilds the current schedule and
compares original output bytes under memcheck, racecheck and synccheck.
Its mutation cases work on isolated copies. Code 95 is an unsupported
input, even when stock rustc rejects the same input with a diagnostic.
