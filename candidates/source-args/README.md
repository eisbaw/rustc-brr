# Whole pico-args library and args-cli executable

On GX10 use `nix-shell --run 'just source-args'` after the
[matched release setup](../crate-batch/README.md). The recipe rebuilds
the CUDA and shared CPU workers. It creates a fresh run directory and
retains captures, Cargo records, probes, traces and raw timing samples.
See Hyp H-cfac3cb0 for observations. The package checksum comes from
the frozen workspace lockfile.

## Compiler boundary

The original eight-job release command builds three units. The fork uses
the [resident service](../whole-batch/README.md) with an absolute
`RUSTC_GPU_BACKEND` client path. Every dirty unit sends one complete input
and receives one final reply.

| Cargo unit | Selector | Device input and output |
| --- | --- | --- |
| bench_input | `RUSTC_GPU_SOURCE_RLIB=bench_input RUSTC_GPU_SOURCE_CONSTANT=bench_input` | SRC5 raw file to API5 typed scalar |
| pico_args | `RUSTC_GPU_WHOLE=pico_args RUSTC_GPU_WIDE=pico_args RUSTC_GPU_INSTANCES=1 RUSTC_GPU_UNWIND=pico_args` | GPU7 indexed optimized MIR to AArch64 ELF |
| args-cli | `RUSTC_GPU_PROGRAM=args_cli` | GPU7 indexed optimized MIR to AArch64 ELF with process entry and allocator shims |

The raw constant path is [shared with tiny](../source-programs/README.md).
The two native units use the post-expansion boundary. Rustc still parses
and expands them, checks types and borrows, optimizes MIR, collects concrete
instances, selects layouts and ABI, and packs the module. The device simplifies
control flow, applies the enabled SSA transforms, lowers instructions and
writes all text, data, relocations and unwind tables. It keeps intermediate
state on device. Rust metadata, archiving, final linking, startup files,
prebuilt std and the panic runtime remain on the host. This experiment
therefore measures a complete native backend alongside substantial host
compiler work.

`RUSTC_GPU_UNWIND` opts a selected GPU7 library into the same cleanup
records used for programs. The indexed encoding carries ordinary Rust
function pointer argument and result layouts. Virtual calls take a
two-word receiver, pass its data pointer and load the method pointer
through a vtable slot in 3..4095. The backend also supports byte fills,
overlap-safe copies, unsigned maximum and 64-bit unsigned saturating add.
The [wide MIR limits](../whole-lexer/README.md) still apply. The inputs
are trusted compiler records. General trait upcasting, dynamic unsized
destruction, foreign calls and arbitrary Rust are outside the tested scope.

## What the gate checks

* Compare every compiler-reported mono item and codegen unit placement with
  matched LLVM. Compare the pristine inventory too. The matched policy
  externalizes seven pico_args helpers. One conversion from two keys moves
  from the caller to the library. Six others gain out-of-line definitions.
  Only the diagnostic LLVM build disables LLVM passes and inlining to
  retain all symbol witnesses.
* Reconcile every emitted definition and import with the object and final
  link, including all nonrelocated instruction bytes. Inspect FDEs and call
  sites and trap entry, startup, Rust main, library methods and caller
  specializations independently. A private executable with LLVM's
  `Arguments::finish` still computes 50 and must fail provenance. Separate
  controls remove a dispatch and mutate Rust main to return a wrong result.
* Compare argument parsing, malformed values, overflow, Unicode, extra
  arguments, panic location and exit status against stock. A separate Rust
  client consumes the actual rlib and checks that a caller guard runs once
  after success and after an unwrap panic in the caller. It also exercises
  vtable slot 32, saturation and overlapping byte moves. Reject slots 2 and 4096. Check
  a no-op and a public scalar type and value edit with independent clients.
* Run CUDA memcheck, synccheck and racecheck on exact captured inputs.
  Measure host events and Nsight device activity separately. Count unions
  of overlapping intervals once. Independent libraries can submit in either
  order. The executable consumes their interfaces. The trace reports
  actual overlap and kernel time fraction, which do not measure SM occupancy.
* Measure cold process creation through shutdown and separately measure
  persistent-service Cargo builds. Each uses fresh targets, one excluded
  warmup and ten paired rounds against pristine. Warm controls include
  the disabled fork, matched LLVM, shared CPU schedule and mask 0 against
  mask 31. Check receipts, shared-schedule optimizer counters, object and
  binary identity. Native timings include process startup with the frozen
  input. The first matched run was slower than stock cold. The warm shared
  CPU and GPU schedules had matching artifacts and statistically
  indistinguishable paired build timings. This single package cannot
  establish the suite-wide 2× goal.
