# GPU-accelerated rustc

**Research prototype · first platform: GX10, NVIDIA GB10, Linux AArch64**

## Product

A developer should be able to select our rustc from Cargo, build a real workspace and run the resulting native program on the CPU. The GPU does the compilation. Existing Rust source, dependencies, build scripts and the application runtime should need no GPU-specific changes. Keep normal rustc selectable as a control.

The [research aim](RESEARCH.md) defines the targets. [Backlog](backlog/tasks) owns delivery and dependencies. [Hyp](hyp) owns hypotheses, falsification criteria, observations, experiment records and evidence.

## What counts as a win

Aim for **10× lower wall time** on the full clean release build. Apply the same
suite, pairing, confidence, runtime and coverage rules at 10× as at the first
2× milestone below. Report the speedup over the matched CPU implementation
separately so improvements from changing compiler algorithms remain visible.

| Measure | Acceptance rule for the first suite claim |
| --- | --- |
| Correctness | All designated workloads build and pass their tests. Zero unexplained differential mismatches or silent fallback. |
| Build latency | Geometric mean of per-workload paired clean release speedups ≥2×, with a 95% lower confidence bound ≥2×. Show every workload. |
| Generated programs | For each runnable benchmark the upper 95% bound on runtime regression is ≤5%. Report executable and text size, memory use and any lost features. |
| Developer loop | Report dev builds, no-op rebuilds and both edit scenarios separately. Investigate any median regression over 10% before recommending the candidate as a default. |
| Coverage | Publish which crates, functions and passes ran on each processor. Include CPU-only dependencies and all link time. A partial corpus result remains a subset result. |

These thresholds and the five-package corpus are fixed for confirmation. A smaller reproducible speedup still merits follow-up. Debugging and diagnosis runs never enter the timing population.

## Current scope

Tentative-vs-Committed = experimental

The goal is a **native GPU port of rustc**, including its language analysis and
production of usable library metadata and machine code. A developer should
eventually be able to run an ordinary Cargo build without changing their crates.
Trace the source of every compilation decision back to the pinned compiler or
document where the implementation differs. A complete port must cover the
compiler's real providers and supported workloads. A replacement for a subset
of Rust demonstrates only that subset.

Use the original compiler sources to identify dependencies. Move a whole
region of interacting queries together and keep its work queues, intermediate
data and results on device. No per-function CPU dispatch or hidden provider
callbacks. Compare candidates with different entry points explicitly. A
resolved-HIR input leaves expansion and resolution on CPU. A typed-HIR input
also leaves type checking there. Neither counts as a full port. Document
remaining linker, standard library, macro, build script and Cargo work.

Focus active development on native compilation. The WebAssembly interpreter
demonstrated feasibility on selected inputs. The JIT experiment stopped before
executing rustc. Neither is part of the current speed experiment.

Favor broad performance experiments. Compare data representation, parallel
work within one unit, concurrent pipelines across units and one stage
processing several units at once. Run only a small correctness proof and
a short timing screen for each variant. Keep longer confirmation for
evidence of a real win. Use a separate candidate directory and Hyp prediction
per boundary. Internal formats may change together. Keep experimental
outputs in isolated targets.
Treat a persistent format freeze, publishing an external interface or replacing
a user's artifacts as an irreversible decision requiring separate review.
No such release is planned in this wave.

## Initial port and its scope

Use a fork of rustc. Replace the middle end and backend **in one integration change per candidate**. Let representations and interfaces change together. Use a small, explicit Rust subset to get the first native executable quickly, then expand coverage. Avoid stabilizing a separate CPU/GPU interface for each pass.

| Region | Initial responsibility |
| --- | --- |
| CPU input | Parse, expand, resolve, type check and borrow check. Preserve diagnostics, compile-time evaluation and metadata. Supply runtime MIR before optimization, layout facts, roots and other required semantic inputs. |
| GPU middle end | Pack or ingest indexed MIR, discover instances, specialize generics, lower to an optimization representation and transform control and data flow. Track def-use, memory effects and calling conventions. |
| GPU backend | Select AArch64 instructions, compute liveness, assign registers and spills, schedule and encode, construct sections, symbols and relocations for ELF objects. |
| CPU exit | Materialize objects, finish rustc metadata and invoke the native linker. Execute the program and compare it with the CPU control. |

The exact split is a research question. Rust queries can demand optimized bodies before codegen. Map those consumers and dependencies before selecting a cut. Specify ownership of drops, panic paths, layout, symbol identity, cross-crate generics, debug info and incremental cache keys. Trace host callbacks, synchronization, buffer lifetimes and high-water memory. Reject unsupported input explicitly in experiment mode. A mixed build must identify every CPU path.

The first executable must use control flow, a generic function, multiple calls and a native link. Prove device execution with a trace and compare observable results across inputs. Expand to real crates, ABI boundaries, clean versus incremental equivalence, randomized defined-behavior programs and relevant upstream tests. Minimize failures before tuning. Retain the pre-tuning measurement.

## Experiments and development speed

- [resident-mir](candidates/resident-mir) owns the first integrated port. Keep intermediate buffers resident and parallelize within large functions.
- [flat-cpu](candidates/flat-cpu) isolates the effect of GPU execution from improvements to data layout and algorithms.
- [crate-batch](candidates/crate-batch) measures whether sharing work across rustc invocations offsets queueing and startup costs.

Give each new candidate its own folder, compiler changes, output directory and Hyp prediction. Share fixtures, run manifests and comparison tools. Keep internal designs independent. Work on candidates and the correctness harness concurrently after the baseline and boundary review. Prefer short experiments that can eliminate a design. Preserve enough evidence to reproduce a negative result.

Use Nix for tools. Run bootstrap and Cargo directly with persistent per-candidate caches. Keep fast incremental development builds separate from matched performance compilers. Time user builds independently of the cost of rebuilding rustc itself.

## GX10 measurement protocol

1. **Freeze inputs.** Include a CLI, a generic-heavy library with a driver, a proc-macro workspace, a compiler workload and a small control. Pin source revisions, lockfiles, feature sets, expected outputs, tests and input data. Prepare dependencies offline before timing. Decide the suite membership before inspecting results.
2. **Match compilers.** Build an untouched control and candidate from the same Rust base. Match bootstrap stage, optimization, assertions, sysroot, linker, LTO, codegen units, target features and job budget. Record compiler hashes, flags, host tool versions, GPU driver, CUDA, clock policy, load, memory and swap. Retain an additional stock compiler reference.
3. **Define the clock.** Measure monotonic wall time from Cargo process start through successful final artifact production. Include build scripts, proc macros, GPU initialization, compilation, transfers, synchronization and linking. Use clean target directories for clean dev and release. Keep dependencies downloaded and distinguish OS cache warmth from compiler state. Use cold worker starts for the primary result. Report persistent worker runs separately.
4. **Replay edits.** Restore the same primed state for no-op, leaf implementation and public API changes. Apply deterministic patches, verify which crates actually rebuilt and compare results to a clean rebuild. Record whether compiler incremental reuse is enabled.
5. **Sample.** Run an untimed preparation trial, then at least ten balanced, randomized CPU/candidate pairs per case. Save order, seed and raw samples. Use the median paired CPU/GPU time ratio per workload and equal-weight geometric mean across workloads. Bootstrap pairs within each workload for 95% intervals. Freeze runtime inputs and repeat program timings in the same manner. Retain failures, outliers and reasons for reruns.
6. **Explain.** Collect Cargo dependency timings, rustc self-profiles, LLVM timings and device traces separately. Reconcile nested events and parallel workers with elapsed time. Model the best possible result by removing eligible work and recomputing the schedule. Measure packing, device work, idle time, host callbacks and the largest functions. Choose the next change from the observed bottleneck.

Keep large traces under `runs/` on GX10. Record the retrievable location, checksum, revision, invocation, environment and compact samples in Hyp. Link observations to experiments and evidence to specific claims. Log unexplained results as observations. Create follow-up work in Backlog and reference the Hyp IDs.

## Delivery order

TASK-001 through TASK-003 establish the protocol, control and measured ceiling. TASK-004 revisits the boundary with that evidence. TASK-005 and TASK-006 produce the oracle and integrated compiler. TASK-007 and TASK-008 expand coverage, profile and refine on GX10. TASK-009 and TASK-010 test alternatives from the same design point. TASK-011 compares the evidence and chooses the next design. Additional targets, including x86-64 and RISC-V, follow demonstrated native results on GX10.
