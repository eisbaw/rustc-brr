# Whole itertools and generic on GX10

From the repository root on GX10 run `nix-shell --run 'just source-itertools'`
after the [matched release setup](../crate-batch/README.md). The recipe builds
the CUDA service, client and shared CPU control. Each run creates a fresh
directory under `runs/` with compiler identities, MIR inventories, native
objects, traps, sanitizer logs, profiler output and raw paired samples.
Hyp H-4e62ffd0 tracks this test of the frozen generic workload.

## Compiler boundary

The locked eight-job Cargo release graph uses O3, 16 codegen units, default
unwinding and no incremental compilation. Cargo builds either 1.19.0 and
bench_input on the host. There are no build scripts or proc macros in this
graph. The other two compilations each submit one indexed module containing
every collected native definition. Both use the resident GPU7 service.

| Unit | Selection | Device output |
| --- | --- | --- |
| itertools 0.14.0, default + use_alloc + use_std | `RUSTC_GPU_WHOLE=itertools RUSTC_GPU_WIDE=itertools RUSTC_GPU_UNWIND=itertools RUSTC_GPU_INSTANCES=1` | One native member of the Cargo rlib |
| generic | `RUSTC_GPU_PROGRAM=generic` | One native object including caller-owned iterator specializations, Rust main, process entry and allocator shims |

This expands the initial TASK-048 selection to the **entire executable**
as recorded before measurement. Caller-side inlining within generic stays
in the device compilation. There is no per-function routing or fallback.
The library and caller may release metadata before codegen completes.
Host rustc still parses and expands both crates, checks types and borrows,
optimizes MIR, collects and instantiates mono items, computes layouts and
ABIs, and packs the module. The device simplifies indexed MIR, assigns
registers, selects AArch64 instructions and writes the ELF including data,
relocations, call sites and unwind frames. Intermediate device state stays
resident until the object is ready. The host writes metadata, archives and
links with prebuilt std and runtime libraries. These host costs remain in
the measured Cargo wall time.

## Additional backend support

The indexed representation now carries the operations exercised by
hashbrown lookup, stable sorting and iterator methods. These include bit
counts, funnel shift, unsigned saturating subtraction, signed right shift,
slice extent, wrapping pointer arithmetic, 64-bit NEON vectors and byte
comparisons. The executable can import external TLS through AArch64
local-exec relocations. The ABI handles two additional integer stack slots,
separate SIMD registers, boolean pair limbs and termination when a panic
crosses a non-unwinding boundary. The unwind writer accounts for stack
argument space below the saved frame pointer and link register. DWARF CFI
describes that layout. The frame pointer x29 addresses the saved pair
16 bytes above SP. A leaf walker in the canary checks two frames across
a call with two stack arguments. The ownership check verifies linked
CALL26, address materialization and TLS patches in `.text`. It locates
private constants by comparing bytes outside the relocation slots in
`.data.rel.ro`. Those data pointers remain trusted.

The image remains bounded. A small input reserves 512 symbol slots.
Larger input reserves 1024, with room estimated from the number of functions.
The packer rejects overflow. Local storage and direct byte copies can reach
8192 bytes at alignment up to 16. The register, field, indirect argument and
aggregate limits in [GPU7](../whole-lexer/README.md) still apply. The test
includes a separate 320-byte indirect result and a CPU caller placing it
between two 320-byte guards. This exercises the byte loop beyond the
signed displacement range of LDUR and STUR. Generic SIMD, arbitrary TLS
models, arbitrary static definitions and arbitrary Rust remain outside
the supported subset.

## Evidence

* Cargo registry checksums and extracted sources, package versions, feature
  lists, compilation freshness and release optimization are checked. Saved
  pre/post Inline scopes include the real generic main and its closures.
  The two CPU controls have no dependency on either selected unit.
* Each diagnostic runs pristine rustc, matched LLVM and GPU7. Matched LLVM
  suppresses late passes and LLVM inlining **only in the inventory run**.
  Against pristine, the selected policy materializes nine additional library
  helpers. Every other mono identity must agree. Matched LLVM and GPU7 must
  agree on all identities, substitutions, CGU placements and linkage.
  Each LLVM CGU retains exactly its placed functions plus any entry point.
  The independent LLVM object union must equal all GPU7 definitions.
  Repeated internal placements coalesce before device submission.
* The gate reconciles requests, native replies, the sole rlib object,
  undefined references, exception tables and all linked function extents
  and instruction bytes, including direct call targets. It traps checked_binomial, a tuple
  iterator step, unique construction, startup and main in private binaries.
  Separate negative controls remove each dispatch, change features, reuse
  another archive, substitute an actual LLVM NEON leaf that still computes
  the correct result, flip a linked call destination bit, and change Rust
  main to return with no output.
* A Python integer-square-root oracle checks distinct sorted perimeters
  including a duplicate at n=30. Pristine comparisons include Unicode,
  overflow, invalid and missing arguments, panic location and exit status.
  CUDA memcheck, synccheck and racecheck replay both full requests.
* Timing uses fresh targets, one excluded warmup and ten balanced paired
  rounds. Cold includes daemon startup and shutdown. Warm controls include
  the disabled fork, matched LLVM, identical CPU schedule and masks 0 and
  31. The gate requires identical artifacts from shared CPU and GPU schedules.
  It records native timings including process startup and executable size.
  Independent host profiling and Nsight tracing attribute costs and check
  physical work. Kernel time fraction measures activity. SM occupancy requires separate counters.

## GX10 result

Run `source-itertools-c84uqcqm` with fork `80b05f2d8` produced 56 library
definitions from 78 placements and 296 executable definitions from 355
placements, plus six shims. Both complete objects passed the ownership,
behavior and sanitizer checks. Median paired Cargo speedups were 0.898×
cold and 1.090× warm. The shared CPU schedule had overlapping paired timing
intervals with CUDA. Twelve kernels occupied 1.260 ms in a 1496.616 ms
trace with no inter-crate overlap. In a separate profile the measured
ceiling from removing all packing and worker intervals was 1.063×.
The 2× build goal remains open.

The emitted program ran 10.67× slower than pristine in the paired warm
measurements and its text grew from 238712 to 402868 bytes. This fails
the native quality gate. Use this path as an opt-in research candidate.
See Hyp E-b42af5ae for raw samples, diagnostic scope and uncertainty.
