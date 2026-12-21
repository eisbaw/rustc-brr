# Whole-rlib AArch64 backend

This experiment replaces code generation for every mono item in a selected rlib.
The submitted program is the crate being compiled. CUDA executes the compiler
on GX10, and the resulting native code runs on its AArch64 CPU.

See [whole-regalloc](../whole-regalloc/README.md) for the default device register allocator and [resident-opt](../resident-opt/README.md) for the earlier cut with GPU MIR optimization.

## Reproduce

Use the project's Nix shell locally and on GX10. Restore the fork with
`just setup` and align both GX10 fork checkouts at that revision as described
in [crate-batch](../crate-batch/README.md). Run `just sync` and
`just pin-inputs` locally. With the verified pristine control and frozen Cargo
cache in place, run on GX10

```sh
just candidate
just preflight
just whole-backend
```

The check prints a fresh directory under `runs/`. It records tool and source
identities, unmodified Unicode package checks, native executions, archive and ELF
inspection, worker requests and responses, Nsight Systems replays and raw
diagnostic durations. The GPU mode of the direct rustc comparison uses the worker
without capture. A separate diagnostic compilation captures the request and
requires an identical object. The Cargo GPU run includes a Python capture
process. Times are single observations without warmup or randomization.
This is a correctness experiment outside the frozen speed suite.

To select one rlib directly, build `just whole-worker` then invoke the fork
with an explicit crate name and, for example,

```sh
RUSTC_GPU_WHOLE=example RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc \
    --edition=2021 -O -Cembed-bitcode=no --crate-type=rlib --crate-name example lib.rs
```

Use `RUSTC_GPU_BACKEND=llvm` for the matched CPU control. Both settings apply
the equivalent of `-Zcross-crate-inline-threshold=never` to that crate. Default
rustc can defer the two Unicode functions to the caller, leaving only data in
the rlib. The checker compiles both functions explicitly, checks the native
symbols reach the consumer, and compares the two predicates for every scalar.
Cargo compiles the original `derive-json` sources with
`--config profile.release.package.unicode-ident.opt-level=3` in both modes.
The normal host-dependency O0 profile also collects foreign methods from core
and is rejected. Each run uses a fresh target. Other crates still use LLVM.

## Compiler boundary

The fork's `rustc_driver_impl/src/gpu/whole.rs` collects every codegen unit
after the CPU frontend, borrow checks, optimized MIR queries, static evaluation
and monomorphization. It packs a little-endian array of 32-bit words. Local
IDs, block IDs and symbol IDs replace pointers. There are six header words,
twelve words per mono item and twenty per instruction. Item offsets address
the names, static bytes, local width table, block indices and instructions
in the same upload. The compiler checks semantic restrictions at this boundary.
The worker checks framing, ranges and limits. Use a trusted local worker.
The response checksum guards against stale data, and provides no authentication.

* `lower` assigns a block per item. Lanes solve register liveness,
  allocate registers and lower MIR operations using 16-byte spill slots,
  fixed temporary registers, two limbs for wide integer locals
  and a saved frame pointer and link register. A per-function scan determines
  instruction and relocation offsets.
* `plan` uses a 128-thread ordered prefix scan for section and symbol layout.
  `GPU_SERIAL_PLAN=1` retains the one-thread control for replay.
* `write_object` emits the AArch64 ELF in parallel, resolving local branches
  and writing code, symbols, string tables, aligned constants, ADRP/ADD and
  CALL26 relocations.
* `publish` copies the finished ELF and an eight-byte length header to mapped
  host pages. The reserved slab is larger than the written data. Nsight sees
  the one input HtoD copy and the publication kernel. The CUDA event intervals
  cover upload, an optional optimizer interval, lowering, layout, emission
  and publication in order. Allocation,
  zeroing, process startup, pipe transfer and teardown are outside them.

rustc creates metadata and archives the sole native object. The host linker
later consumes its relocations. This direct path starts
one worker process per selected crate. The [resident service](../whole-batch/README.md)
shares a worker across invocations.
There are no intermediate result reads or CPU assembler steps.

## Current limits

This is a restricted optimized MIR backend for AArch64 Linux. Functions use
the Rust ABI with up to three unsigned, char or bool arguments and one such
result up to 64 bits. It accepts internal immutable pointer-free statics,
byte addressing, selected reference and Option projections, unsigned arithmetic,
a subset of 128-bit operations, binary branches, loops and direct local calls.
Unsupported MIR, generic instances, duplicate definitions, foreign calls,
unwind cleanups and mixed crate output fail the selected build. The frame
limit is 250 locals and the image limit is 8,192 items and 64 MiB. There is
no debug info, unwind table generation or cross-crate LTO. Selector and worker
settings are experimental and should be used with fresh Cargo targets.

## Stress checks

After preparing the matched release pair, run `just whole-check` on GX10.
The gate uses seed 520023 and retains the Rust source, expected output,
responses, diagnostic logs and results in a new `runs/whole-gate-*` directory.
Each mode compiles 64 exported functions calling a private helper. The
integer modes exercise narrow calls in loops, boolean arguments and wide
shifts with nonzero upper limbs. The memory mode writes through mutable
slices. Each linked client runs 4,096 cases against the same-fork and
pristine LLVM builds and a Python reference. The gate rejects altered
requests and stale replies, checks compiler flags, compares repeated
and serial layout replays, and requires identical responses under
Compute Sanitizer memcheck, synccheck and racecheck.

Use the built-in AArch64 GNU/Linux target, default frame options and a
trusted local worker. Direct GPU library invocations require
`-Cembed-bitcode=no` because the worker produces no LLVM bitcode. Cargo
supplies that flag in the measured release configuration. This backend
rejects target-feature overrides, custom LLVM arguments, passes
and plugins, profiling, coverage and sanitizer instrumentation, patchable
entries, stack-size metadata and stack protection. It supports neither
custom target specifications nor downstream LTO consumers. The input
validator checks framing, ranges and selected ABI invariants. It relies
on rustc for well-typed MIR, valid memory accesses and initialization.
The driver checks receipt hashes, the ELF header, section order and
extents and executable text flags before installation.

Run `just whole-audit` for GPU4. Seed 520023 generates a long arithmetic
chain with live values across a call. The native client exercises bounds
panic recovery and a caller Drop through the same large frame. Corruption
checks change a division literal, operand width, destination index and
panic ABI in separately replayed requests. No corrupt output is executed.
