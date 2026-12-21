# Whole executable and source constant

On GX10, use `nix-shell --run 'just source-programs'` after the [matched release
setup](../crate-batch/README.md). This requires the current Rust fork and all
relevant worker binaries. The recipe rebuilds the CUDA and shared CPU workers.
It verifies the unchanged `tiny` release package with its `bench-input` dependency.
The output directory in `runs/` contains the exact inputs, receipts, raw Cargo
logs, traces, disassembly inputs, control outputs and timings. Hyp holds the
measurement record.

## Two compiler boundaries

| Selected unit | Driver selection | Single upload | Final output |
| --- | --- | --- | --- |
| bench_input | `RUSTC_GPU_SOURCE_RLIB=bench_input RUSTC_GPU_SOURCE_CONSTANT=bench_input` | SRC5, isolated scope and raw file | API5, source span, scalar width and value |
| tiny | `RUSTC_GPU_PROGRAM=tiny` | GPU7, entire indexed monomorphic MIR module | AArch64 relocatable ELF with native entry, allocator shims, text, data, relocations and unwind tables |

The service client is the absolute `RUSTC_GPU_BACKEND` and uses the existing
[resident protocol](../whole-batch/README.md). Set `GPU_SSA_MASK=31` for the
device optimization groups or `0` for their disabled control. The basic
simplification and register allocation still run in either case. The timed
LLVM selector control keeps `RUSTC_GPU_PROGRAM`, selects `RUSTC_GPU_BACKEND=llvm`
and unsets both source selectors. The disabled fork and pristine control have
no selectors. Do not mix the HIR selector into program requests.

The constant path supports one public ASCII-named unsigned primitive constant
initialized with decimal digits. The GPU tokenizes the raw file and checks the
declaration and integer range. The driver validates and translates the API5
record to a literal declaration for rustc metadata. There is no host source
body parser, MIR evaluation or native body on this path. The archive has
`lib.rmeta` and `lib.rmeta-link` only. Separate LLVM clients import the archive
with the correct and incorrect exact types, before and after the public edit.

The executable still uses the host Rust frontend, including expansion, type
and borrow checking, MIR preparation, monomorphization, ABI, layout, symbol and
allocation discovery. Prebuilt std, panic runtime, startup files, external
libraries and final linking also stay on the host. The GPU receives one
complete module, keeps IR, machine fragments and ELF planning resident and
publishes the finished object. A dependent pair has no inter-crate kernel
overlap. The parallel region here is across item blocks and within function
bodies. There is no performance inference about larger independent graphs.

GPU7 reserves the top bit of the CGU count for exception support. Three extra
indices follow the 512-entry symbol map for the personality slot, LSDA section
and panic-in-cleanup import. Each unwind edge carries either zero for ordinary
propagation, a one-based cleanup block or all ones for double panic. The device
writes one FDE and table per function, including cleanup-only landing pads
which save the exception pointer for `_Unwind_Resume`. The external caller in
`catcher.rs` tests recovery outside GPU frames. Standard release unwind,
ordinary Rust `fn()` indirect calls and the bounded [wide MIR
subset](../whole-lexer/README.md) are the tested scope. This is not a general
LLVM replacement. The [source-args](../source-args/README.md) graph also
selects library cleanups and typed indirect calls. Unbounded modules and
general Rust source parsing remain outside this path.

## Interpreting the checks

* Untimed diagnostic builds compare all mono item identities with pristine
  rustc and CGU placements with matched LLVM. Only the diagnostic LLVM build
  uses `-Cno-prepopulate-passes -Zinline-llvm=no` to retain symbols. Compare
  every text definition, import and FDE with the captured device object and
  check final text offsets and all nonrelocated instruction bytes. Resolve
  direct calls, ADRP/ADD pairs, relaxed ADR and local-exec TLS patches
  against the final symbol, PLT and constant locations. The linker
  may retain private std copies under the same name elsewhere.
* Disposable executable copies trap independently at process entry,
  `lang_start` and Rust main. The harness must reject a missing dispatch,
  substituted stock executable and wrong-output mutation. It also checks
  argv, invalid numeric inputs, nested drops, catch and
  double panic, optimizer liveness and CUDA sanitizers.
* Separate diagnostics measure host self-profile events and Nsight device
  activity. Host events are inclusive. Ceilings remove only disjoint worker
  intervals, or those plus packing, from the profiled Cargo wall time.
* Timed builds use the frozen eight-job Cargo release command, one excluded
  warmup and ten balanced paired rounds with clean targets. Cold includes
  service creation through shutdown. Warm measures Cargo against an already
  listening service. Host and GPU schedules must share request, object,
  optimizer counters and executable bytes. Repeated native process timings
  include process launch and use the small frozen input. The GPU backend
  still lowers the sum as a loop, so these runs cannot establish throughput
  parity at large valid arguments.
