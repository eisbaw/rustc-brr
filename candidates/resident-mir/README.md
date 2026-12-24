# resident-mir

Primary candidate. The `rust/` submodule is the editable compiler fork. Its local branch is `gpu/resident-mir`. Use the [development configuration](dev.toml) for fast iterations and a separate matched build for performance trials.

## Decision from GX10

Keep the first port contiguous from cleaned runtime MIR through an ELF object. It tests whether one GPU submission can handle a whole crate. The [GX10 replay](../../hyp/evidence/E-4751c3d1-cf4b-4b4f-9b43-4ddee492a65d.md) estimated **1.35×** geometric mean speedup with the selected work free under the observed schedule. None of the five cases reached 2×. The [unclassified share](../../hyp/evidence/E-940d5bda-878f-4936-89b6-8cf3437487fb.md) was 6–54%. That makes an independent worker launch per small crate a poor bet for the suite target.

Collect cold start, dispatch and packing costs separately from the first run. Before spending a second round optimizing kernels, separate process startup, the link and earlier Rust queries in the unknown time. Test sharing a worker across crates without delaying metadata. If more headroom is needed, measure moving earlier dataflow such as MIR liveness before borrow checking, while retaining Rust diagnostics. Keep the frozen suite intact. A larger workload needs its own results.

## First native program

For paired timing through linking, prepare the [matched release compiler and service](../crate-batch/README.md), sync sources, run `just pin-inputs` locally and then `just linked` in the GX10 Nix shell. The [harness](../../tools/linked.py) compares pristine LLVM, a newly launched GPU worker and the immediate persistent service with both the original and the optimized selector. It runs one warmup per mode followed by all 24 permutations in shuffled order. The original control uses the same O3 frontend, client and service. Only its client resets the optimization request to zero with `GPU_BATCH_ORIGINAL_SELECTOR=1`. The two inputs are the three-definition pilot and the [16-definition tree](../flat-cpu/compare.py). The service stays alive throughout. Fresh means a new process and CUDA context, with warm system caches.

The clock includes the optimized kernel build, common CPU caller compilation and native link. The [caller](../../tools/oracle/runtime.rs) times 500,000 native calls separately and reports a checksum. Runtime ratios above one mean slower generated code. The harness checks output agreement, GPU worker object parity and records observed order, system snapshots, compiler process CPU time and largest-process peak RSS. The persistent service has separate memory and startup figures. The 95% intervals bootstrap paired ratios within each fixture. For the [initial results](../../hyp/evidence/E-746896aa-f9dc-4904-b649-c53a56d52ab0.md), neither warm build ratio excluded one, and both programs failed the runtime target. These results predate the O3 optimizer. This measurement excludes Cargo and unsupported crate forms.

Restore the fork with `just setup` in the local Git checkout, then align, sync and pin the GX10 sources. On GX10, after `just build` and building the isolated control, run `just worker` and `just oracle --worker "$PWD/runs/worker"` from the repository root in the Nix shell. The [first run](../../hyp/evidence/E-cd2d067c-a368-432a-b589-18a4eaa12249.md) covers the pilot and a second arithmetic variant. To reproduce one compilation directly with the fixture files from `tools/oracle/`, set the three paths to absolute paths for the worker and both compilers.

```sh
RUSTC_GPU_BACKEND="$worker" "$fork_rustc" --edition=2021 --crate-type=lib --emit=obj \
  -C panic=abort -C overflow-checks=no -C debuginfo=0 -Zvalidate-mir=no \
  kernel.rs -o kernel.o
"$control_rustc" --edition=2021 driver.rs -C link-arg=kernel.o -o probe
```

Use a `#![no_std]` library with one `#[no_mangle] pub extern "C" fn gpu_entry(x: u64, n: u64) -> u64`. Loop exactly `n` times. Each iteration calls a local step function that invokes `choose<T: Copy>(flag: bool, a: T, b: T) -> T` with `x < 10`, `x + 3` and `x - 2`. Select the first value when true. Evaluate both arguments with wrapping integer arithmetic. Preserve both calls in the first GPU version. Expected cases include (0, 0) → 0, (0, 1) → 3, (9, 2) → 10 and (u64::MAX, 1) → u64::MAX − 2.

Link the same Rust driver declaring the external C function against each object independently. Build the oracle with the pristine control, the same flags and no opt-in. Compare process status, stdout, stderr, ABI, exported symbol and linked results on GX10. Check relocations against their actual call targets even when CPU optimization changes instruction layout. Capture source, seed, compiler identities, flags and a minimized reproducer on mismatch. Perturb a result to prove the test fails. This fixture establishes subset correctness only.

## Native Cargo dependencies

On GX10, use the Nix shell with the pinned development fork, matching standard library and rebuilt workers. Run `just cargo-gpu` after syncing and pinning the sources. The [Cargo checks](../../tools/gpu_cargo.py) cover two modes. Both use rustc's metadata writer and archive linker. The dependency and consumer have ordinary Rust sources and no GPU build script.

- Set `RUSTC_GPU_RLIB=pilot` to replace LLVM for the entire named rlib. Use the [supported exports](#public-symbols) and select panic abort. The tests call a mangled Rust function, edit the implementation, then change which function a public alias exports. The alias edit must rebuild the consumer even though native dependency bytes stay identical.
- Set `RUSTC_GPU_RLIB=rustc_lexer::is_whitespace` or comma-separated `crate::function` entries to select public top-level Rust functions. A supported signature is `fn(char) -> bool`, `fn(u8) -> bool` or `fn(u64, u64) -> u64`. rustc supplies mangled symbols, prevents inlining, retains external LLVM declarations and appends the native GPU module after local LLVM optimization. The selected graph may call other selected functions in the same crate. LLVM handles remaining definitions and rustc still performs its usual CPU queries for metadata and monomorphization. Set `RUSTC_GPU_BACKEND=llvm` with the same leaf selection for the matching LLVM inline policy. See [real-rust](../real-rust/README.md) for a locked example across two libraries.

Run the frozen compiler example from the GX10 workspace root.

```sh
export RUSTC="$PWD/candidates/resident-mir/rust/build/host/stage1/bin/rustc"
export RUSTC_GPU_BACKEND="$PWD/runs/worker"
export RUSTC_GPU_RLIB=rustc_lexer::is_whitespace
export CARGO_TARGET_DIR="$(mktemp -d "$PWD/runs/lexer-XXXXXX")"
cargo build --manifest-path benchmarks/Cargo.toml --release --frozen -p compiler
"$CARGO_TARGET_DIR/release/compiler" 'fn main() { let answer = 42; }'
ar t "$CARGO_TARGET_DIR"/release/deps/librustc_lexer-*.rlib
unset RUSTC RUSTC_GPU_BACKEND RUSTC_GPU_RLIB CARGO_TARGET_DIR
```

Expect output `16` and an archive member ending in `.resident_gpu.rcgu.o`. The selector matches rlib crate names, which can occur at multiple package versions. Other units stay on CPU. A crate name absent from the graph selects nothing, so verify the archive. Selected dependencies require release-style settings with no debug info, overflow checks, compiler incremental reuse, branch protection, linker-plugin LTO or cross-crate LTO. Cargo still tracks source edits. rustc adds the selector and backend path to environment dep-info and the worker to file dep-info. Use isolated target directories across compiler builds, service changes and registry experiments.

[GX10 evidence](../../hyp/evidence/E-f56e80e2-2c68-4e3c-9d52-c3531b77063d.md) records 31 CPU-only Cargo artifacts and one mixed artifact across five clean frozen workloads. The test compares worker and archive bytes, checks CPU relocations to the GPU symbol and runs a separate consumer on every Unicode scalar. This measures functional coverage.

## Public symbols

Standalone objects and whole GPU rlibs support unmangled `extern "C" fn(u64, u64) -> u64` exports and public `#[inline(never)]` Rust functions taking one or two `u64` arguments and returning `u64`. rustc supplies the mangled Rust symbol. The GPU emits each export even when no local function calls it. The O3 selector preserves calls to these roots. Keep generic helpers private. The driver rejects public generic functions, unsupported public signatures and Rust exports that may defer code generation to a consumer.

`just coverage` compares the O0 and O3 symbol tables with LLVM, verifies the call relocation and links separate Rust callers. The compiler version contributes to the crate identifier, so exact symbol comparisons use the same fork with the GPU disabled. The pristine control also links and runs its own exported names.

All GPU modes reject AArch64 branch protection before dispatch. The BTI test inspects the pristine compiler's entry instruction and requires the fork to refuse the same flags without creating an object. The test allows a mismatched sysroot solely for disassembly of an unlinked object.

## One integration boundary

For broader functional checks, sync the sources, run `just pin-inputs` locally, then run `just worker` and `just coverage` on GX10. The results directory includes the pinned source, compiler and worker identities, unit-level rejection records and reproducer commands for the scalar probes.

The coverage run tests spills, constant folding, dead assignments and two instantiations of a generic function. At O3 it additionally compares seven native programs against LLVM across boundary and random inputs, checks the disassembly and requires three explicit rejections. It runs the original Rust generic inference test and checks one LLVM boolean ABI assertion on CPU. The opt-in compiler must also preserve a parser error. The GPU test adapts the two upstream function bodies to the pilot ABI.

A separate copy of the CLI uses a Cargo build script to compile a GPU kernel and link it into a CPU binary. Editing the kernel and a public CPU dependency tests Cargo invalidation against clean builds. The kernel itself is compiled afresh whenever requested. Finally the unmodified corpus runs each ordinary Cargo compile command as a GPU rejection probe with an isolated output directory, then as an explicitly separate CPU build. These probes test the output and flag contract before inspecting MIR. These rejection checks deliberately omit the rlib selector. Use none of these instrumented builds for timing.

At Rust `520023de`, intercept [the driver](rust/compiler/rustc_driver_impl/src/lib.rs) after `full_analysis` and its callback, before MIR output, metadata or `Linker::codegen_and_build_linker`. With the opt-in unset, retain CPU code generation. With only `RUSTC_GPU_BACKEND` set, require object-only output, a named file and the supported flags. End this invocation after publishing the object. No LLVM fallback or second codegen.

| Owner | Contract |
| --- | --- |
| Rust frontend | Keep type checking, borrow checking, CTFE, errors, layout and drop elaboration. [Analysis](rust/compiler/rustc_interface/src/passes.rs) ensures the local `mir_drops_elaborated_and_const_checked` query. [MIR transformation](rust/compiler/rustc_mir_transform/src/lib.rs) leaves it in `Runtime(PostCleanup)`. Enumerate local functions, check `is_stolen()` and borrow only long enough to copy each body. Refuse tainted, missing or already consumed bodies. Validation can force `instance_mir` early, and `optimized_mir` steals the input. |
| Instance discovery | Skip [stock collection](rust/compiler/rustc_monomorphize/src/collector.rs) because it asks for `instance_mir`. Supply definitions, exported roots, type parameters and direct call substitutions. The GPU follows reachable calls and interns each (definition, concrete types) once. Substitute local types and resolve call targets there. Limit generic use to scalar copies and selection. Reject trait dispatch, associated types, foreign bodies, shims and const generics. Generalizing requires rustc's normalization, mentioned-item and mono-time checks before accepting more Rust. |
| Host exit | Check status, length and format, write a temporary object and rename on success. A separate CPU invocation supplies the driver, runtime and native linker. The normal [codegen backend](rust/compiler/rustc_codegen_ssa/src/traits/backend.rs) and [link step](rust/compiler/rustc_codegen_ssa/src/back/link.rs) remain the oracle. The Cargo path uses `CompiledModules` and CPU metadata encoding. Exported generic MIR remains outside the whole-rlib contract. |

Accept plain scalar locals, copies, moves, constants, wrapping u64 addition/subtraction, unsigned comparisons, bool branches, jumps, direct calls and returns. Ignore storage markers only for address-free locals. Reject projections, pointers, aggregates, memory operations, destructors, cleanup paths, unwinding, inline assembly, debug output and unsupported attributes or MIR, even in otherwise unused functions. Exercise these as explicit negative cases. A failure exits nonzero, identifies phase and offending item/block or flag, and produces no new object.

Disable incremental **input crate** compilation and LTO in this pilot. Keep compiler development incremental. Before allowing reuse, make packed MIR a tracked query keyed by body, type and layout dependencies, target ABI, flags, compiler and worker version. Verify clean versus edited builds. Until then reject cache requests that could skip extraction.

## Optimized scalar code

The [O3 comparison](../../hyp/evidence/E-17a21e3b-7bfb-44dc-97d7-0c5242ebba46.md) removed all call edges on the pilot and tree. The unpinned pilot missed the runtime quality target. A diagnostic replay pinned to each of two CPU classes passed on both. Retain the unpinned result and report core capacity separately for future native runtime trials.

Word four of the zero-based [GPU5 header](wire.hpp) is the explicit optimization request (0 through 5 encode 0, 1, 2, 3, s and z). Level 3 tries the [bounded optimizer](optimize.hpp) on non-spilling exports. Every other level uses the original selector and preserves the call edges. Rebuild the fork, worker, flat worker and batch service together.

One lane per export symbolically executes pure scalar MIR, including local calls and both sides of branches. It interns expressions in topological order, folds sums with matching conditions and emits unsigned comparisons, conditional selects, shifts and immediate arithmetic. A counted loop may keep the two arguments live at the header when the zero-trip exit returns the first argument and each iteration decrements the second by one. The emitted leaf uses x0 and x1 for arguments and x2 through x15 for temporaries. If no export retains calls, drop all helper bodies before ELF layout.

Each block owns a fixed arena with 192 expression slots (including the failure sentinel), 16 frames and a 512-step execution budget. Failed proofs, cycles beyond the supported loop, register pressure and expansion over the code budget retain the original GPU lowering. The flat worker uses identical logic. Unsupported Rust still fails before code generation.

## Generated native checks

On GX10, prepare the [matched release compilers](../../docs/gpu-experiments.md#performance-control)
and run `just worker batch` and `just differential` in the project Nix shell.
The [generator](../../tools/differential.py) defaults to seed 520023. Use
`just differential --seed 42` to change the arithmetic constants and comparison
boundaries. Each seed produces 160 exported programs in one crate. The shapes
combine five control flows, four helper call patterns, generic or direct
selection, both unsigned comparison directions and two arithmetic forms.
The same shapes recur across seeds.

Each export receives 68 fixed and pseudorandom input pairs plus three inputs
around its own comparison threshold. Loop counts stay below 257. Python
computes expected results with unsigned 64-bit wraparound. The harness links
and runs LLVM, flat CPU8 and CUDA objects at O0 and O3. Both worker paths must
consume identical MIR and produce identical ELF bytes at each level. The
disassembly check counts exports with stack frames as conservative lowering
and frameless exports as optimized. A separate GPU compilation increments one
return value to prove that the comparison catches a wrong answer.

Keep the printed `runs/differential-*` directory. It contains source, commands,
inputs, expected results, native outputs, packed requests, objects and compiler
identities. A wrong answer writes a `.failure` file with the first differing
input and a one-line replay command. The deliberate `gpu3-mutant.failure`
is expected. To check the actual O3 request with Compute Sanitizer, run from
that directory on GX10.

```sh
compute-sanitizer --tool memcheck --leak-check full --error-exitcode 42 \
  --log-file memcheck.log ../worker < gpu3.mir > memcheck.o
cmp gpu3.o memcheck.o
```

The [four-seed GX10 run](../../hyp/evidence/E-bbea14a5-e96d-4117-9d58-a0d7d46a875b.md)
records the native checks, arithmetic mutations and O3 sanitizer replay.

## Resident data and execution

[GPU5](wire.hpp) accepts up to 4,112 definitions and 4,224 possible instances counting both scalar specializations of each generic. Each definition supports 32 locals, 256 MIR instructions, up to three arguments, at most one generic type parameter and a NUL-terminated symbol up to 1,023 bytes. Each nine-word definition starts with a word offset to the packed symbol. Leading definitions are the exported roots. In a selected Rust leaf, the host expands a multiway character or byte switch into wrapping subtraction and zero-test blocks. The AArch64 emitter clears the unspecified upper bits on entry for 32-bit char and 8-bit byte arguments. Reject requests over 16 MiB and objects that exceed the 4 MiB output buffer including reserved section space.

The [worker](worker.cu) launches four [kernels](kernels.hpp). One block propagates reachable type substitutions and one lane orders the discovered helpers. Separate blocks run per instance, with one lane per instruction during dataflow. A block scans per-instance code, relocation and name lengths before the final kernel scatters disjoint ELF slices. Symbols start with undefined, followed by local helpers and global exports. The worker sizes scratch by the maximum operation count and possible instance count. It downloads the result header first, then the object bytes.

1. **Pack once.** One worker process per invocation initially. Send a length-delimited little-endian request on stdin with version, counts, roots, type table, names and contiguous arrays of functions, locals, blocks, statements, operands, successors and substitutions. Use 32-bit indices and offset/count ranges, 64-bit literals, no compiler pointers. Return object bytes on stdout and trace diagnostics on stderr. Check ranges and size arithmetic before allocating.
2. **Bound memory.** Reserve a request-owned arena for input, instances, work queues, live sets, code and object bytes. Start with a 256 MiB total per request and record peak bytes. Bound expansion and scratch by capacity and reject overflow before writing. Retain buffers until the final stream fence. Keep all intermediate compiler state on device between upload and result retrieval. Keep an error slot with stage and failing index.
3. **Transform and allocate.** Schedule independent instances across blocks, with lanes for instructions and bitsets. Specialize, fold constants, simplify branches and eliminate dead pure assignments. Preserve calls at O0. Solve backward liveness to a fixed point across loop edges. Color interfering locals or assign spill slots. Stage argument moves without clobbering sources and protect live values across calls. Use deterministic instance order and prefix sums for disjoint output ranges.
4. **Emit on device.** Use AAPCS64 at the export and a consistent scalar convention internally. Pass arguments in x0–x7 and return in x0. Preserve used callee-saved registers and the return address across calls. Keep SP 16-byte aligned, reserve x18, and check branch ranges. Construct little-endian ELF64 ET_REL for EM_AARCH64 with aligned .text, .rela.text, .symtab, .strtab and .shstrtab. Encode local branches after layout. Use R_AARCH64_CALL26 on BL instructions with function symbols, zero addends and byte offsets. Keep internal helpers local and expose only gpu_entry in the pilot.

Measure time and bytes at both boundaries, per-stage work and spills, kernel launches, host waits, allocation failures and link time. Preserve a pre-tuning Nsight Systems trace and a separately timed uninstrumented run. On GX10 use the [matched CUDA host toolchain](../../hyp/evidence/E-025f0631-07ca-4622-a668-8e8c0ef062c5.md).

Hyp predictions cover [whole-crate residency](../../hyp/predictions/P-8524ba3b-5b33-44a1-84ac-56bc7885169c.md), [flat CPU scaling](../../hyp/predictions/P-1fe8903a-58bd-4e88-974b-99090996f2a7.md) and [shared worker costs](../../hyp/predictions/P-9412d2a7-3605-41cd-abaa-6dc5f7a1c74f.md). Use the same programs and device-independent transformations for the CPU comparison. Report queue delay and startup alongside any throughput gains.
