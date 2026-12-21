# Whole-crate GPU code generation for stateful Rust

GPU3 extends the [whole-rlib backend](../whole-backend/README.md) at the
optimized MIR boundary. The first target is the complete, unchanged
`adler2` 2.0.1 library with default features disabled. The GPU compiles
the library. A Rust consumer executes the resulting AArch64 code on the CPU.

## Reproduce

Use the repository Nix shell on both machines. Restore the fork with
`just setup` in the local Git checkout. Align the GX10 development checkout
with the gitlink and fast-forward the separate release checkout as described
in [crate-batch](../crate-batch/README.md). Run `just sync` and
`just pin-inputs` locally. Keep the pristine release control in place.

On GX10, populate the extra registry package once with network access.
This dependency is outside the frozen Cargo suite. The checker verifies
the archive against SHA-256
`320119579fcad9c21884f5c4861d16174d0e06250625266f50fe6898340abefa`
and compares the unpacked sources with the archive.

```sh
cargo info adler2@2.0.1 --registry crates-io
just candidate
just whole-memory
```

The check prints the run directory. It contains compiler and input digests,
release timings, consumer outputs, mono inventory, per-function operation
counts, native objects, disassembly, linked call sites and Nsight Systems
traces. To run a direct GPU compile from the GX10 project root use

```sh
RUSTC_GPU_WHOLE=adler2 RUSTC_GPU_MEMORY=1 RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc \
    --edition=2021 --crate-name adler2 -Cembed-bitcode=no --crate-type=rlib -O -Cpanic=abort \
    -Ccodegen-units=1 -Zinline-mir=yes -Zinline-mir-hint-threshold=200 \
    -Zcross-crate-inline-threshold=never --out-dir runs \
    "${CARGO_HOME:-$HOME/.cargo}"/registry/src/*/adler2-2.0.1/src/lib.rs
```

Select `RUSTC_GPU_BACKEND=llvm` for the same-fork LLVM control. The checker
also builds with the unmodified compiler and the same inlining settings.
The inline hint threshold keeps core helpers in the caller and leaves three
external functions and one internal function for this library.

## Ownership and memory model

The CPU runs the Rust frontend, optimized MIR passes, monomorphization,
layout and ABI queries, constant evaluation, metadata generation and
archiving. The fork's `gpu/whole/memory.rs` indexes local places, layouts,
aggregate fields, byte offsets, dynamic indices, slice components, symbols
and panic locations in one image. Its operation records carry MIR operands.
The target stack frame, instructions, branches and ELF are computed on device.
There are no per-function submissions, intermediate host reads or CPU
codegen fallbacks for the selected rlib. The final consumer and native
linker use the CPU toolchain.

* `lower_memory` assigns a CUDA block to each symbol. Only function blocks
  select instructions. One lane lays out aligned stack slots, then 128 lanes
  stride over the operations. Each operation loads all source components
  before stores, including aggregate construction. Calls honor Rust scalar
  and scalar-pair layouts, including intra-pair padding. Slice metadata,
  pointer strides and field accesses remain explicit. This mode retains
  all memory effects and cannot be combined with `RUSTC_GPU_OPTIMIZE`.
* `plan` and `write_object` build a single relocatable ELF. Bounds failures
  and diverging format panics call the actual Rust runtime through CALL26
  relocations. ABS64 entries in `.rela.data.rel.ro` preserve the file pointers
  in compiler-evaluated, static caller locations. Unhandled assertions fail
  compilation. `publish` writes the ELF and an eight-byte length header to
  mapped host pages. The local worker attaches the two response checksums.

The worker expects trusted local rustc input. Limits include 64 MiB per
image, 8,192 symbols, 1,024 locals, a conservative 4,080-byte frame bound,
16-byte local alignment, 64-byte values and eight temporary GPRs per
aggregate. Contiguous copies support 1, 2, 4 and multiples of 8 bytes.
Rust call boundaries support up to three explicit scalar or scalar-pair
arguments and a scalar, pair or unit result. Boolean and floating ABI
components, indirect calls, most external calls, nonlocal mono items, generic
instances, unwind, cleanup blocks, debug info and incremental builds are
unsupported. The driver requires AArch64 Linux with panic abort and
overflow checks off. Use fresh targets. The sanitizer and wire hardening
work is tracked in TASK-029.

## Evidence

Hyp H-a0e4ab22 records the GX10 run at
`runs/whole-memory-u8g5h5gf`. The two libraries were built in control, fork
LLVM and GPU order. Each GPU build was repeated with capture. The checker
requires a single matching native object, direct linked calls to every
definition, byte-identical serial and parallel layout replays and one HtoD
transfer followed by the four device kernels. In `adler2` the 351 operations
include eight bounds checks and a format panic. The consumer checks 78 input
cases including empty and unaligned slices, four-byte and 22,208-byte
boundaries, multiple chunks, split calls, saved state and resumed writes
against an independent byte-by-byte mod-65,521 calculation. The second crate
exercises mutable slices, raw pointers, a reordered struct, literal pair
arguments and pair returns. It checks matching panic locations, messages
and SIGABRT against both LLVM controls. A deliberately wrong literal must
break the client.

The cold rustc and consumer measurements are single diagnostics. The
consumer time includes the independent checker. The experiment misses a
speed improvement on both libraries. Its small grids and fixed-register
stack code leave substantial work for device utilization and code quality.
These data cannot establish Cargo speed or SM occupancy.

To repeat the sanitizer checks on either captured library, set `dir` to
its `record` directory and run from the project root

```sh
set -eu
for tool in memcheck synccheck racecheck; do
    compute-sanitizer --log-file "$dir/$tool.check" --tool "$tool" \
        --error-exitcode 42 runs/whole < "$dir/request" > "$dir/$tool.reply"
    cmp "$dir/reply" "$dir/$tool.reply"
done
```
