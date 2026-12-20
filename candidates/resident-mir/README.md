# resident-mir

Primary candidate. The `rust/` submodule is the editable compiler fork. Its local branch is `gpu/resident-mir`. Use the [development configuration](dev.toml) for fast iterations and a separate matched build for performance trials.

## Decision from GX10

Keep the first port contiguous from cleaned runtime MIR through an ELF object. It tests whether one GPU submission can handle a whole crate. The [GX10 replay](../../hyp/evidence/E-4751c3d1-cf4b-4b4f-9b43-4ddee492a65d.md) estimated **1.35×** geometric mean speedup with the selected work free under the observed schedule. None of the five cases reached 2×. The [unclassified share](../../hyp/evidence/E-940d5bda-878f-4936-89b6-8cf3437487fb.md) was 6–54%. That makes an independent worker launch per small crate a poor bet for the suite target.

Collect cold start, dispatch and packing costs separately from the first run. Before spending a second round optimizing kernels, separate process startup, the link and earlier Rust queries in the unknown time. Test sharing a worker across crates without delaying metadata. If more headroom is needed, measure moving earlier dataflow such as MIR liveness before borrow checking, while retaining Rust diagnostics. Keep the frozen suite intact. A larger workload needs its own results.

## First native program

For paired timing through linking, prepare the [matched release compiler and service](../crate-batch/README.md), sync sources, run `just pin-inputs` locally and then `just linked` in the GX10 Nix shell. The [harness](../../tools/linked.py) compares pristine LLVM, a newly launched GPU worker and the immediate persistent service. It runs one warmup per mode followed by two shuffled sets of the six possible orders. The two inputs are the three-definition pilot and the [16-definition tree](../flat-cpu/compare.py). The service stays alive throughout. Fresh means a new process and CUDA context, with warm system caches.

The clock includes the optimized kernel build, common CPU caller compilation and native link. The worker currently uses the same lowering at all optimization levels. The [caller](../../tools/oracle/runtime.rs) times 500,000 native calls separately and reports a checksum. Runtime ratios above one mean slower generated code. The harness checks output agreement, GPU worker object parity and records observed order, system snapshots, compiler process CPU time and largest-process peak RSS. The persistent service has separate memory and startup figures. The 95% intervals bootstrap paired ratios within each fixture. For the [initial results](../../hyp/evidence/E-746896aa-f9dc-4904-b649-c53a56d52ab0.md), neither warm build ratio excluded one, and both programs failed the runtime target. TASK-015 tracks optimized code quality. This measurement excludes Cargo and unsupported crate forms.

On GX10, after `just setup`, `just build` and building the isolated control, run `just worker` and `just oracle --worker "$PWD/runs/worker"` from the repository root in the Nix shell. The [first run](../../hyp/evidence/E-cd2d067c-a368-432a-b589-18a4eaa12249.md) covers the pilot and a second arithmetic variant. To reproduce one compilation directly with the fixture files from `tools/oracle/`, set the three paths to absolute paths for the worker and both compilers.

```sh
RUSTC_GPU_BACKEND="$worker" "$fork_rustc" --edition=2021 --crate-type=lib --emit=obj \
  -C panic=abort -C overflow-checks=no -C debuginfo=0 -Zvalidate-mir=no \
  kernel.rs -o kernel.o
"$control_rustc" --edition=2021 driver.rs -C link-arg=kernel.o -o probe
```

Use a `#![no_std]` library with one `#[no_mangle] pub extern "C" fn gpu_entry(x: u64, n: u64) -> u64`. Loop exactly `n` times. Each iteration calls a local step function that invokes `choose<T: Copy>(flag: bool, a: T, b: T) -> T` with `x < 10`, `x + 3` and `x - 2`. Select the first value when true. Evaluate both arguments with wrapping integer arithmetic. Preserve both calls in the first GPU version. Expected cases include (0, 0) → 0, (0, 1) → 3, (9, 2) → 10 and (u64::MAX, 1) → u64::MAX − 2.

Link the same Rust driver declaring the external C function against each object independently. Build the oracle with the pristine control, the same flags and no opt-in. Compare process status, stdout, stderr, ABI, exported symbol and linked results on GX10. Check relocations against their actual call targets even when CPU optimization changes instruction layout. Capture source, seed, compiler identities, flags and a minimized reproducer on mismatch. Perturb a result to prove the test fails. This fixture establishes subset correctness only.

## One integration boundary

For broader functional checks, sync the sources, run `just pin-inputs` locally, then run `just worker` and `just coverage` on GX10. The results directory includes the pinned source, compiler and worker identities, unit-level rejection records and reproducer commands for the scalar probes.

The coverage run tests spills, constant folding, dead assignments and two instantiations of a generic function. It runs the original Rust generic inference test and checks one LLVM boolean ABI assertion on CPU. The opt-in compiler must also preserve a parser error. The GPU test adapts the two upstream function bodies to the pilot ABI.

A separate copy of the CLI uses a Cargo build script to compile a GPU kernel and link it into a CPU binary. Editing the kernel and a public CPU dependency tests Cargo invalidation against clean builds. The kernel itself is compiled afresh whenever requested. Finally the unmodified corpus runs each ordinary Cargo compile command as a GPU rejection probe with an isolated output directory, then as an explicitly separate CPU build. These probes test the output and flag contract before inspecting MIR. TASK-013 tracks native Cargo support. Use none of these instrumented builds for timing.

At Rust `520023de`, intercept [the driver](rust/compiler/rustc_driver_impl/src/lib.rs) after `full_analysis` and its callback, before MIR output, metadata or `Linker::codegen_and_build_linker`. With the opt-in unset, leave rustc unchanged. With it set, require object-only output, a named file and the supported flags. End this invocation after publishing the object. No LLVM fallback or second codegen.

| Owner | Contract |
| --- | --- |
| Rust frontend | Keep type checking, borrow checking, CTFE, errors, layout and drop elaboration. [Analysis](rust/compiler/rustc_interface/src/passes.rs) ensures the local `mir_drops_elaborated_and_const_checked` query. [MIR transformation](rust/compiler/rustc_mir_transform/src/lib.rs) leaves it in `Runtime(PostCleanup)`. Enumerate local functions, check `is_stolen()` and borrow only long enough to copy each body. Refuse tainted, missing or already consumed bodies. Validation can force `instance_mir` early, and `optimized_mir` steals the input. |
| Instance discovery | Skip [stock collection](rust/compiler/rustc_monomorphize/src/collector.rs) because it asks for `instance_mir`. Supply definitions, exported roots, type parameters and direct call substitutions. The GPU follows reachable calls and interns each (definition, concrete types) once. Substitute local types and resolve call targets there. Limit generic use to scalar copies and selection. Reject trait dispatch, associated types, foreign bodies, shims and const generics. Generalizing requires rustc's normalization, mentioned-item and mono-time checks before accepting more Rust. |
| Host exit | Check status, length and format, write a temporary object and rename on success. A separate CPU invocation supplies the driver, runtime and native linker. The normal [codegen backend](rust/compiler/rustc_codegen_ssa/src/traits/backend.rs) and [link step](rust/compiler/rustc_codegen_ssa/src/back/link.rs) remain the oracle. Cargo integration later needs `CompiledModules`, CPU metadata encoding, stable symbol identities and dependency tracking for exported generic MIR. |

Accept plain scalar locals, copies, moves, constants, wrapping u64 addition/subtraction, unsigned comparisons, bool branches, jumps, direct calls and returns. Ignore storage markers only for address-free locals. Reject projections, pointers, aggregates, memory operations, destructors, cleanup paths, unwinding, inline assembly, debug output and unsupported attributes or MIR, even in otherwise unused functions. Exercise these as explicit negative cases. A failure exits nonzero, identifies phase and offending item/block or flag, and produces no new object.

Disable incremental **input crate** compilation and LTO in this pilot. Keep compiler development incremental. Before allowing reuse, make packed MIR a tracked query keyed by body, type and layout dependencies, target ABI, flags, compiler and worker version. Verify clean versus edited builds. Until then reject cache requests that could skip extraction.

## Resident data and execution

The pilot accepts up to 16 definitions with 32 locals and 256 MIR instructions each. Each definition takes up to three arguments and at most one generic type parameter. See [wire.hpp](wire.hpp) for the packed request and [worker.cu](worker.cu) for the three device launches. Instance discovery and ELF layout are serial on device. Independent instances use separate blocks with one lane per instruction during dataflow. The cold worker allocates a fixed arena and downloads a full result buffer for each invocation.

1. **Pack once.** One worker process per invocation initially. Send a length-delimited little-endian request on stdin with version, counts, roots, type table, names and contiguous arrays of functions, locals, blocks, statements, operands, successors and substitutions. Use 32-bit indices and offset/count ranges, 64-bit literals, no compiler pointers. Return object bytes on stdout and trace diagnostics on stderr. Check ranges and size arithmetic before allocating.
2. **Bound memory.** Reserve a request-owned arena for input, instances, work queues, live sets, code and object bytes. Start with a 256 MiB total per request and record peak bytes. Bound expansion and scratch by capacity and reject overflow before writing. Retain buffers until the final stream fence. Permit one upload and one result download, with no intermediate host queries. Keep an error slot with stage and failing index.
3. **Transform and allocate.** Schedule independent instances across blocks, with lanes for instructions and bitsets. Specialize, fold constants, simplify branches and eliminate dead pure assignments. Preserve calls. Solve backward liveness to a fixed point across loop edges. Color interfering locals or assign spill slots. Stage argument moves without clobbering sources and protect live values across calls. Use deterministic instance order and prefix sums for disjoint output ranges.
4. **Emit on device.** Use AAPCS64 at the export and a consistent scalar convention internally. Pass arguments in x0–x7 and return in x0. Preserve used callee-saved registers and the return address across calls. Keep SP 16-byte aligned, reserve x18, and check branch ranges. Construct little-endian ELF64 ET_REL for EM_AARCH64 with aligned .text, .rela.text, .symtab, .strtab and .shstrtab. Encode local branches after layout. Use R_AARCH64_CALL26 on BL instructions with function symbols, zero addends and byte offsets. Keep internal helpers local and expose only gpu_entry in the pilot.

Measure time and bytes at both boundaries, per-stage work and spills, kernel launches, host waits, allocation failures and link time. Preserve a pre-tuning Nsight Systems trace and a separately timed uninstrumented run. On GX10 use the [matched CUDA host toolchain](../../hyp/evidence/E-025f0631-07ca-4622-a668-8e8c0ef062c5.md).

Hyp predictions cover [whole-crate residency](../../hyp/predictions/P-8524ba3b-5b33-44a1-84ac-56bc7885169c.md), [flat CPU scaling](../../hyp/predictions/P-1fe8903a-58bd-4e88-974b-99090996f2a7.md) and [shared worker costs](../../hyp/predictions/P-9412d2a7-3605-41cd-abaa-6dc5f7a1c74f.md). Use the same programs and device-independent transformations for the CPU comparison. Report queue delay and startup alongside any throughput gains.
