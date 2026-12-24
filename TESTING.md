# GX10 research gates

The [PRD](PRD.md) owns the speed and quality targets. The
[frozen Cargo suite](benchmarks/README.md) is the denominator for the 2× goal.
Keep its sources, profiles and lockfile fixed. Additional published crates,
wide graphs and compiler stressors get separate results. Register each
candidate's prediction, input, comparator, unit of time and failure condition
in Hyp before collecting the observations used to judge it.

For performance exploration, start with the [short screening protocol](#native-rustc-analysis-and-metadata).
Use the full gates below when making a suite claim or selecting a default.

## What can support a speed claim

1. Use the same host, pinned control and verified release fork, job budget,
   optimization and linker. Record any intentional scheduling difference.
   Keep worker hashes, source identity, order, errors and raw measurements.
2. Measure Cargo launch through exit after native linking. Use empty targets,
   frozen offline inputs, one excluded warmup and at least ten randomized,
   balanced paired trials. Freeze the contender before confirmation. Use
   cold starts for the primary 2× gate. Report persistent workers separately including
   service startup. Profile in separate runs. Count simultaneous intervals
   once when attributing elapsed time.
3. Check expected output, Cargo freshness, symbols, CPU/GPU coverage and
   worker identity. Compare with the same fork with the experiment disabled.
   Use a matched flat CPU implementation where available. If it cannot
   compile the same input, mark the algorithm control unavailable and
   limit attribution to the complete compiler configurations. Show fallback, rejection and
   CPU-only units explicitly. A GPU analysis of a body and a GPU-emitted
   body are different claims. An IR replay cannot establish build speed.
4. Report every package's paired median and 95% bootstrap interval, plus
   an equal-weight release geometric mean resampling within each package.
   A lower bound below 2× misses the build target. Apply the PRD runtime
   quality gate (per-program runtime ratio upper 95% bound ≤1.05) and check
   clean dev, no-op, leaf and public edits before recommending a default. Never omit a
   failing package, serve cached objects as clean builds or count a drop
   in optimization level as a speedup. Account for total host concurrency
   across Cargo jobs, frontend pools and workers. Compare policies under a
   matched CPU budget and isolate scheduling changes from algorithm changes.

## Correctness and concurrency

Run local `just test` and `just e2e` in the Nix shell. The latter is a
native environment smoke test. Use GX10 for the compiler gates. Run
`just oracle --worker "$PWD/runs/worker"`, `just coverage`, `just cargo-gpu`
and `just differential` for changes to the common pipeline. For a new mode
exercise the changed path explicitly. Capture a deliberate wrong result,
missing dispatch or stale input and require the check to fail.

For schedules of the same transformations compare packed requests, live sets
or equivalent intermediate results, and output ELF bytes against a deterministic
reference. For differing transforms check ABI and execution against LLVM and
an independent result. Include joins, loops, spill pressure and uneven sizes.
Reorder independent submissions and check each response against the correct
crate, including failed neighbors. Report launch geometry and host concurrency
separately. Prove simultaneous device work using timestamped device activities
correlated to requests and a deliberately serialized control. Run CUDA memory, synchronization and race
checks on changed kernels after integration. Preserve the seed, failing input,
command, tool versions and traces for a mismatch before reducing it.

## Whole-crate compiler checks

The [historical Cargo experiment](candidates/integrated/README.md) at
`4b0cdece6` compiled one function on GPU. Its 1.028× cold result applies to
that revision and policy only. The [whole backend](candidates/whole-backend/README.md),
[earlier MIR pipeline](candidates/resident-opt/README.md) and
[stateful backend](candidates/whole-memory/README.md) now operate on whole
libraries. The original optimizer and stateful modes use different MIR
boundaries. [GPU4](candidates/typed-mir/README.md) combines both at the early
cut and checks unwinding. On GX10 in the prepared Nix shell run `just whole-check whole-backend`
then `just resident-opt whole-memory typed-mir`. See the
[setup instructions](docs/gpu-experiments.md#run-the-whole-crate-checks) for prerequisites. Keep the Cargo profile
override for Unicode and the abort-only Adler case out of the frozen suite.

* For each selected crate reconcile rustc's inventory across all codegen
  units with the indexed definitions, statics, imports, symbols and native
  archive members. Confirm the linked client calls the emitted definitions
  and compare the captured response with the actual archive object. Report
  any remaining host instantiation, queries, metadata, archiving and linking.
  Rejection must fail the selected build without installing a substitute.
* Trace from the first input transfer through the single completed object.
  Check the sequence and sizes of copies, kernels and mapped writes. Check
  for intermediate reads, hidden callbacks and CPU code generation. For
  concurrent crates report distinct, correlated requests and the union of
  kernel intervals divided by elapsed time **in that same trace**. Include
  launch geometry and active work per grid. Neither this fraction nor grid
  size measures SM occupancy. Separate worker startup, teardown, queueing
  and profiling overhead. Never divide replay times by a different build's
  wall time.
* Compare stock and same-fork LLVM with identical source and documented
  inlining rules. Match panic mode and ABI. Include a second client that
  observes memory after calls, partial writes and resumed state. Verify
  panic locations and behavior. Use a wrong field offset, spilled value or
  missing symbol to prove the check detects a bad object. For earlier
  frontend cuts compare rejected programs and diagnostics too.
* Time the generated program separately from the correctness oracle.
  Preserve disassembly and function sizes. Static stack access counts
  help diagnose excess spills. Apply the runtime quality gate to paired
  executions even when the object shrinks. For any broader speed claim,
  keep new measurements separate from the historical controls.

The frozen `compiler` input is ASCII. Use the same binary in a separate
untimed run with a Greek identifier and a combining mark. Verify the
linked path executes both libraries' GPU definitions. An inline copy
in a CPU caller can make a correct result misleading. For device type
checking use negative tests that reach the GPU before host semantic
analysis can reject them. Require an identifiable device diagnostic.

The TASK-022 traces can estimate which stage to port next by replaying
the observed Cargo schedule with a union of compiler events removed.
Nested queries disappear with their parent. Record event names, removal
order and retained dependencies. A model that gives the GPU zero cost
cannot establish a build speedup.

## From raw source to Cargo

The [hardened run](hyp/evidence/E-f623f2c0-f209-4524-b260-ecf9d1c8a42e.md)
covered two libraries in one of five graphs. Even removing those entire
units from its observed schedule gives only 1.148× across the suite with
the other packages at parity. Recompute the critical path before claiming
that a broader policy can reach 2×. Use Cargo's UTC build start for unit
offsets and the full process interval for the denominator. Check each
selected LLVM emission against the corresponding Cargo unit within the
10 ms rounding tolerance. A shifted clock must fail. Keep the tolerance
out of the modeled savings.

Keep three experiments distinct when reporting [compiler throughput](hyp/evidence/E-71e4e698-235f-4590-9b4a-b84403419eff.md).

| Experiment | Required proof | Failure example |
| --- | --- | --- |
| Raw Rust to ELF | Match uploaded bytes to the source file, arm the CPU-session tripwire and link an independent caller to the measured objects. | A disabled device route reaches the normal rustc frontend. |
| Source to Rust library | Trace device-produced export names, signatures, layouts, dependency identities and object bytes into an rlib that an unmodified pinned rustc can consume. | A metadata invocation type checks bodies on the CPU or silently imports an old signature. |
| Clean Cargo to executable | Reconcile every selected unit with physical submissions, native archive members, linked symbols and observed behavior. Include host-only units. | Cargo replays stderr from a fresh dependency and the harness counts it as new GPU work. |

For source-to-library trials allow host framing, version-specific metadata
encoding, archive packaging and linking. Test Cargo's combined
`--emit=dep-info,metadata,link` and separate metadata-only requests.
Bind all outputs to one crate identity, active configuration, source
bundle and compiler profile. Require accurate module dependencies and
reject stale results after failure. Inventory every host query. Do
not feed parsed bodies, expression types, MIR, host-selected instances
or generated code into that route. Require one source submission and a
final object and interface or a diagnostic per crate. For a graph, count
transfers of dependency interfaces separately. A device index or size
read on the host between passes fails residency. A worker trace by itself
cannot prove the driver bypassed CPU compilation. Check the process tree,
use a guard before host parsing, and deliberately attempt a CPU fallback.

Build unchanged clients against stock and GPU libraries. Compare outputs,
panic locations and cleanup, state after mutation, and diagnostics for
invalid clients. Run the frozen patches exactly as specified. They leave
the registry pair untouched. In a separate generated graph edit one
selected source library in place. Change private behavior, break a public
signature, verify the unchanged stock client is rejected, repair it and
compare each state with an independent clean build. Also change a module
and a library template independently in disposable copies of a multi-file
dependency. Require a changed request and reject stale responses.

On a clean or dirty unit require a new physical request for each selected
compilation and forbid reuse of native results. Match Cargo's fresh flags
to the expected rebuilt set. Fresh units must submit nothing, including
on a no-op. Distinguish metadata-only units and constants with no native
code from missing native dispatch. Check same-path server replacement
behind an unchanged client with a tracked identity or refuse stale reuse.
Swap two valid metadata records or alter a type while retaining the same
symbol. Require a rejection or an oracle failure before counting a sample.
Never execute a deliberately memory-unsafe object.

### Controls and quality

* Use `just whole-source`, `just whole-hir`, `just whole-instances`,
  `just whole-lexer`, `just whole-cargo`, `just whole-audit` and
  `just whole-batch` on GX10. Run `just whole-confirmation` separately
  with no other jobs from this project. Follow the [setup](docs/gpu-experiments.md).
  Direct GPU rlibs require `-Cembed-bitcode=no`. Keep the exact SRC1
  command separate. A probe that fails due to invalid flags cannot test
  a code generation error.
* Compare stock, disabled fork, matched LLVM materialization and the same
  indexed algorithms on CPU where implemented. Give each contender the
  same inputs, class of output and job budget. Hold forced inlining rules
  and symbol ownership fixed for attribution. Require the selected
  definitions in materialized controls. Leave stock unchanged and
  document which definitions it inlines or removes. Record unsupported
  controls explicitly.
* For the 16-library diagnostic, call all 8,192 functions and verify
  every response against the independent model. Check cold lifetime,
  warmed service and serialized execution separately. Bind request IDs
  to physical streams and timestamps. Report overlapping kernel time,
  union, actual functions, padded slots, queue time, peak arena use and
  resident memory. Show natural submissions separately from forced bursts.
* Keep the frozen checked-process latency gate. Add a second, untimed
  setup with randomized paired in-process loops over runtime-supplied
  inputs, live output checksums and a deliberate wrong-result control.
  Separate launch cost from code quality. Record disassembly, frame size,
  dynamic memory operations where measurable and text size. Diagnose
  regressions even for CPU-only graphs before recommending a default.

## Native rustc analysis and metadata

**Screen first.** A new candidate needs a small proof case, a timed
comparison with its nearest control and one failure that the comparison
would catch. Use representative real Rust inputs, build only the changed
tools and keep the artifacts. Save the command, hardware, flags, input
identity, timing window and results, including slower runs. A short
screen can rank the next experiment. It cannot certify a release.

For the [native scheduler screen](candidates/performance-screen/README.md)
use the documented Nix shells, matching fork and release compilers.
After syncing and pinning, run `just worker batch flat performance-screen`
on GX10. For repeat measurements on unchanged verified binaries use
`python3 candidates/performance-screen/run.py`. New candidates should
expose a focused Just recipe for their own comparisons. Use an opt-in
instrumented sibling for missing query events and keep the pristine
control unchanged. Report absent signals and separate tracing overhead.

Reserve `just source-confirmation` and the full comparison protocol above
for contenders that warrant a suite claim. See the [GX10 setup](candidates/source-confirmation/README.md).
Keep development smoke and performance runs separate.
The [native comparison](hyp/evidence/E-66008582-04d3-4479-b0c6-593d618735d8.md)
on fork `7fbfed3f1` missed both gates. The [stage replay](hyp/evidence/E-c230042b-52bc-406a-a46c-af69d456257b.md)
estimated 1.152× if LLVM optimization and object emission were free,
1.324× if the broader backend were free and 1.758× if the selected
units' semantic and backend stages were free. Those are different
zero-cost scenarios on one instrumented schedule. On that schedule, the current selection cannot reach 2× through
elimination of those stages alone.

### Measure the compiler boundary for finalists

1. Freeze the graph, enabled units, compiler revision, host query allowlist,
   first device input and expected outputs in Hyp. Record how much work ran
   before the handoff, including analysis forced during expansion, const
   evaluation or coherence. Capture each provider's key, dependency, wait
   and cache state during a separate diagnostic pass. Include calls made
   by workers outside the main compiler thread.
2. Count root bodies and specializations independently from a stock build.
   Preserve span identity, parent closures, anonymous constants, generated
   items, crate identity and substitutions in comparisons. Attribute each
   required result to a single producer. Permit multiple consumers.
   Reject a missing root, a cache hit on another revision or a CPU body
   query after the declared handoff. A provider tripwire must fail on an
   intentionally injected call.
3. Build from real inputs with no captured results or precomputed query
   answers. Compare with pristine rustc, a disabled fork, the same indexed
   work on CPU and matched LLVM where applicable. Require CPU/GPU agreement
   on canonical facts, diagnostics, exported metadata and object bytes when
   the algorithms match. Use an independent stock consumer to exercise
   generics, drop, reborrows, unwind and edited dependencies. Retain the
   earliest disagreement and reduce it to a test.
4. Distinguish readiness from execution. Show simultaneous forward progress
   on independent crates and independent bodies using device timestamps.
   Include a serialized control. Record queue depth, blocked dependencies,
   actual ready work, live memory and host synchronization. Trace lookup,
   transfers, GPU computation and final artifact publication. Report
   overlap as a union on the same clock, separately from SM occupancy.
5. For each profile record wall time with LLVM active, named rustc work
   active, overlap, other work and unknown time. The LLVM group covers
   module optimization, LTO and emission. Attribute lowering from MIR to
   rustc. Do not equate elapsed spans with CPU samples or potential savings.
   Replay critical-path changes jointly, preserving metadata releases,
   launcher startup, linking, build scripts and observed dependency order.

### Decide whether to expand

A stage comparison starts before packing and ends after the result is
usable. Report cold and warm runs with the same production checks and
compiler options. Claim a GPU advantage only if the paired lower 95%
bound against the identical CPU schedule exceeds 1. Report stage wins
apart from total Cargo time. A slower or incorrect candidate remains
experimental. Require the existing build and runtime gates for any
recommendation. Keep the 8,192-function SRC1 object experiment separate.
Its [matched repeat](hyp/evidence/E-5b056ec5-95cb-4e51-aaa9-b307eb495874.md)
measured 16.47× over materialized rustc and 1.11× over the same compiler
on CPU. Reproduce the comparison after changing its native algorithms.

### Native analysis after the failed lexer journey

The [failed Cargo comparison](hyp/evidence/E-0dbf5144-7504-4b9f-a6a8-881a2bfcb3dc.md)
establishes a refusal baseline. `just analysis-journey` currently **expects**
failure. Preserve it as a control when adding a successful path. Count
separately the 74 bodies, 67 inference roots, 2,190 expressions, required
instances, declarations, emitted symbols and executed definitions of
the frozen lexer. The [13 accepted typed roots](hyp/evidence/E-d61477b9-f674-42a9-84bb-e63597950464.md)
cover only 114 expressions. An auxiliary graph or type propagated through
an unsupported body cannot count as checked code. On rejection require
a nonzero exit, the earliest unsupported input, and no new usable artifact.

Prioritize **resolved HIR across the dependency graph** for latency.
Use typed HIR as an independent control for coverage. In the
[three paired schedule replays](hyp/evidence/E-6b46fdf7-113e-48b5-9f91-c1964910dc94.md),
the stock median budget for all replacement work on the critical path
was 10.12 ms after resolution across four crates. With host type checking
retained across those crates the projection missed 2× by 25.52 ms
even with zero replacement cost. These bounds depend on the observed
schedule. Recompute them after changing startup or dependency edges.

Run each screen from a prepared GX10 checkout using a focused Just recipe
in the Nix shell. Require `preflight` and `verified_candidate` from
[control.py](tools/control.py) for release comparisons. Rebuild and hash
the current workers. Pin input and dependency bytes. Use fresh targets
and `cargo --frozen` offline. A past run directory is never a prerequisite.

1. **Successful native execution.** Reuse the generated 8, 64 and 192
   body inputs and caller in [the recorded scaling experiment](hyp/evidence/E-568ab012-f577-47d4-af18-9c93c4d5f451.md).
   Use only the source generator and six-pair caller from the archived
   `experiment.sh` in D-8d309fcb. Its executable paths are historical.
   Regenerate images with the current fork. Run the entire resident
   compiler with the old serial object planner, the new schedule and
   the same algorithm on CPU. Keep flags and inputs identical. Require
   byte-identical objects and checked facts for a scheduling change.
   Link with stock rustc and compare all boundary pairs. Include imported
   call relocations and identify any LLVM materialization of unicode-xid.
   Compile two valid module-qualified functions with
   the same emitted short name. Require successful handoff, device
   `Duplicate` on the second declaration and no object. A host error
   cannot test this guard. Measure upload through publication before
   judging any improvement. The serial layout consumed 96–97% of kernel
   time at 192 functions. On [failed inputs](hyp/evidence/E-e2b89060-4a62-409c-aa1c-6505fbf82137.md)
   it instead ran only as far as the refusal. Time failures separately.
2. **Original Rust semantics.** Take the complete pinned `cursor.rs`,
   including `nth_char` and `bump`, unchanged in a release module.
   Use an independently compiled stock caller to compare UTF-8 byte
   offsets, embedded NUL, empty input, lookahead and progression past EOF.
   Compare a renamed copy to detect matching by spelling. Reject a
   type-incompatible method with the same short name. Check a conditional
   move and an invalid reborrow against rustc. Match the diagnostic class
   and primary source range for supported diagnostics. Report the first
   divergence on the full library. Require separate execution receipts
   for each input policy. Resolved inputs carry written syntax, resolved
   paths and candidate declarations. Only the typed control may supply
   inferred adjustments, field indices, selected methods or substitutions.
   Compare these results independently after device compilation.
   Keep custom calling conventions,
   compiler-provided layout and any precompiled dependency code explicit.
3. **Rust imports and edits.** Begin with a standalone library in the
   supported language. Require a pristine dependent Cargo unit using
   ordinary imports and no test adapter. Match a clean build and an
   interface edit with their independent stock equivalents. Break the
   signature and require the unchanged caller to fail before repairing
   it. Require a physical worker request bound to the executable and
   archive member for each dirty unit selected for GPU work, zero for
   fresh units, and invalidation or refusal on same-path replacement.
   Compile a stock caller against metadata-only output and link its
   object to the corresponding combined archive and require link failure
   with the stale archive. Document any foreign-item ABI. Test stale declarations
   and stale code under fresh receipts separately before publication.
   Use the pinned upstream ABI switch and the stock sysroot. Compare
   metadata to the same emission mode. [Stock crate hashes can differ](hyp/evidence/E-2fbe348e-eb9c-4438-8b82-a9487da11a6a.md)
   between metadata-only and combined output. Guard host queries through
   archive completion. A declaration-only host encoder must describe
   every CPU operation. Success on this library leaves the full lexer
   and its exported generic MIR as separate requirements.

For the warm screen use one warmup and at least five observations.
Repeat a promising result in shuffled independent processes. Profile
separately and check GPU activity order within its own clock, then
correlate with host API order. Report the active lanes, serialized
regions, actual joint progress and total submitted work. Charge early
initialization and final teardown. One-shot, persistent and deferred
lifetimes are [different experiments](candidates/early-context/README.md).
Use [live submissions](candidates/stage-service/README.md) to judge
batching and record zero grouping when dependencies prevent it.
Measure Cargo launch through native link against pristine, disabled and
matched CPU on the same supported crate. Keep one-shot results primary.
Only report persistence with a real service implementing the same input
policy. Compare measured critical-path costs against the four-crate replay
budget separately, preserving startup and dependency order. A reduction
alone cannot predict a full-graph speedup.

## Full lexer and stock imports

The [coverage comparison](hyp/evidence/E-8a5980c4-61e6-42c5-a93e-d78113be2343.md)
found 15 of 67 roots accepted somewhere across three early compiler
paths. Those roots contain 136 of 2,190 expressions. Never sum their
individual coverage counts. Require one candidate to compile a complete
library before crediting it with coverage across the library.

1. **Stock compatibility control.** Use the exact Rust 2018 package,
   2015 unicode-xid dependency and pristine Rust 2021 client. Start with
   the working concrete MIR backend. Bind the opt-in to the pinned
   release compiler and explicit stock sysroot. Verify the recorded
   sysroot digest before selecting it. Rebuild and fingerprint the
   compiler and native workers after edits. Leave the default fork
   unchanged. The stock client must import both dependencies, call the
   GPU definition of `first_token` on multibyte input and exercise
   generic code instantiated from exported MIR. Require the expected
   output, the actual archive member and a trap in a disposable copy.
   The earlier fork metadata must still fail with E0514. Reconcile
   definitions against the same materialization policy and report the
   pristine inventory independently. The previous figures were 86 and
   75. CPU optimized MIR and CPU metadata are explicit costs here.
2. **Whole-module lowering.** Use a single typed structural image from
   the pinned fork. A CPU type checker can supply selected definitions,
   adjustments and types. Guard against local THIR, MIR, borrow checking,
   monomorphization and codegen in this projection. Compare GPU output
   offline to a separate stock compilation with identical sources, flags
   and dependency identities. Keep lexical scopes separate from solved
   regions, loans and drops. Index types, generic arguments, binding
   modes, capture bases and projections, use kinds and upvar types.
   Printed debug strings alone cannot establish identity.
   Require all 74 body owners and 67 roots.
   Use definition and local IDs plus source ranges to join records.
   Reconcile the 2,190 input expressions, 234 method sites, closure
   environments and generated impls. Explain all elided constructors and
   compiler-generated temporaries. Map each owner to the appropriate
   stock MIR phase. An [earlier trace](hyp/evidence/E-625f8dc0-c88d-41fc-b0d0-bfd35192b959.md)
   observed 73 MIR builds and 66 borrow checks. Keep built MIR and
   drop-elaborated MIR separate with matched panic and optimization
   settings. Reconcile missing records explicitly. Compare ordered
   effects, definitions and uses, projections, discriminants, branch
   destinations, cleanup and destruction after normalizing numbering.
   A node visit, type echo or liveness equation alone cannot demonstrate
   executable lowering. Change one real call destination and one branch
   target independently and require detection.
3. **Executable evidence.** Carry the same instruction records through
   ownership checks, optimization, instruction selection and ELF without
   a host decision in between. Scope reductions separately by listing
   every unchanged function, callee and runtime import. Include
   `scan_escape` or `advance_token` and every reachable local callee in
   the first execution proof. A stock caller may adapt arguments to a
   private ABI in this proof only. Require byte offsets and outcomes on
   valid and malformed escapes or token streams including non-ASCII,
   NUL and EOF. Repeat after a source edit that changes the result.
   Reject an invalid loan and an omitted local body before output.
   Preserve the [three additional guard probes](hyp/evidence/E-b8c105bf-a914-4240-aa9e-b00ac06c0582.md)
   when reusing the cursor implementation.
4. **Latency and reuse.** In the four-unit Cargo graph, record which
   units invoke the compiler, the physical requests and which kernels
   overlap. Measure with cold setup and teardown, and separately with
   a live shared context. A fresh worker per unit cannot establish
   persistence. Bind requests to fresh nonces and verified executables.
   Keep the frozen timing run separate from the editable path copy.
   Require a failed unchanged caller on an API break, successful repair,
   and zero physical requests for fresh units. Compare identical CPU algorithms including a multicore
   control where available. Charge instrumentation outside the
   denominator only if collected in a separate process. The
   [10.12 ms replay budget](hyp/evidence/E-6b46fdf7-113e-48b5-9f91-c1964910dc94.md)
   assumes replacement across the entire graph from resolution onward.
   The previous one-shot GPU setup alone exceeded 300 ms. Measure host
   work and any lifetime change before interpreting a kernel win.

## Native code before host MIR

The [first execution proof](hyp/evidence/E-d3614b8a-5114-43bc-a175-da399bc82f91.md)
covered 347 of 2,190 expressions in nine local bodies through one
typed submission. It left parsing, inference and captures on CPU.
Verify every claimed increase against fresh inputs. A graph is not
an executed function. Keep the 74 lowered owners, the emitted bodies,
the constant dependencies, the dynamic probes and the importable
library inventory separate. The [audit](hyp/evidence/E-c7c61fff-573f-4c9f-87e0-476dfaab9b2a.md)
includes the six mutation controls and individual ABI probes.

Use a focused Just recipe in the Nix shell on GX10. Stage new files
before `just sync pin-inputs`. After changes to the fork, fast-forward
the release checkout to the pinned commit before `just candidate`.
Rebuild affected workers and verify compiler, worker and dependency
identities before recording samples. Require the existing release
preflight and fresh targets. Repetitions inside a worker measure region
reuse only. Warm Cargo timing requires a verified service across builds.

1. **Parallel compiler passes.** Use the exact same QIN5 bytes on the
   existing and new schedulers in each trial. Preserve reachable PC
   membership, live local dependencies, errors and native behavior.
   Compare canonical instruction and edge sets if order changes. For
   fixed layout require identical bytes. Include 40 input results,
   both source versions and all nine symbol traps, bad borrow, missing
   lookup, wrong core and whole-library attempts. Keep a single upload
   and terminal return. For latency use core 6, one excluded warmup,
   at least five measured repetitions and three shuffled process pairs
   with one CPU implementation of each distinct algorithm. Record
   one-shot and reuse separately. In the previous cold diagnostic,
   visit, requests, select and sizeBodies consumed 5.15 of 5.60 ms
   in kernels. Compare fresh traces separately from the warm 3.308 ms
   GPU and 0.357 ms CPU medians. Check identical work and the critical
   path before attributing a speedup to parallelism.
2. **Larger graphs.** Starting at owner 62 (`first_token`), follow
   local Call and Closure targets and local constant references in
   expressions and patterns. The audit suggests 27 callable bodies
   with 1,018 expressions plus owner 9 (`EOF_CHAR`). Check the graph
   on fresh stock dumps, including code removed by optimization.
   Change the sentinel from NUL to `/`. Compare a lone slash, which
   now starts a line comment, and `//abc`, which must terminate at EOF.
   Verify that all three pattern uses and the ordinary value in
   `nth_char` follow the changed scalar. Include embedded NUL and
   unterminated strings. Use timeouts. Pass nonempty strings to
   `first_token`. Empty input would panic on unwrap. Exercise
   Unicode identifiers, nested comments, malformed literals, numbers,
   lifetimes, raw strings and operators. Compare complete variants,
   payloads and byte lengths through a separately compiled caller.
   Check both unicode-xid predicates. Account for all imports, their
   identity, compilation and execution. Trap the root, `advance_token`,
   a cursor method and a literal helper in disposable binaries. Repeat
   with a semantic edit, missing local definition, invalid loan and
   stale dependency. Code for selected local callees must come from
   the same resident compilation. Reject unsupported cases explicitly.
3. **Earlier input and packing.** Profile expansion, declaration
   export, inference, path rendering and writes separately. Use the
   same release compiler and upstream sysroot. A compact encoding
   must give the same downstream decisions on both source variants.
   Keep a provider census and injected refusals for local type checking
   on the resolved path and for THIR, MIR, loans and mono collection on
   both paths. No answer tables from a prior compilation. Compare
   adjusted types, selected methods, substitutions, captures, places
   and control flow offline. Keep the independent CPU-equivalent
   worker. Include diagnostics and native execution. Re-evaluate the
   10.12 ms whole-graph budget using the same dependency ordering.
4. **Delivery and quality.** Measure a locked `first_token` Cargo
   client from fresh targets and after edits on a separate path copy.
   The frozen compiler workload also requires `tokenize` and its
   closure, owners 63 and 65. Keep both denominators separate.
   Record source identity,
   archive membership, metadata origin, physical GPU requests, cold
   and warm wall, pristine CPU results and native runtime. A private
   ABI or foreign-item adaptation must be explicit. It cannot satisfy
   the full lexer import criteria. Keep the earlier dispatch, stale
   object, broken API and no-op controls. Test code quality separately
   with the same driver, repeated originals and changed source. Retain
   all timings, including the stock comparison. The first unescape
   program took 8.76 ms versus 0.98 ms stock for 2,047 copies of 40
   inputs. Report the 1.05 and 2× gates independently.

## Native iterator and compiler workload

The [typed delivery audit](hyp/evidence/E-edd421f3-2339-4dfd-b1a8-812831c98252.md)
exercised a 27-definition graph through a stock client. It still missed
the public entry in the [frozen program](benchmarks/compiler/src/main.rs).
The [resolved graph](candidates/lexer-infer/) proves inference on a
different set of nine definitions. Neither establishes whole-library
coverage. Preserve those inputs and the later [MIR control](candidates/stock-whole/).
Use the paired compilers, guards and timing rules above.

1. Follow `tokenize` through the opaque return, move closure, captured
   slice, `first_token` and both Unicode predicates. Compare against
   fresh stock facts for owners 63 and 65 and their actual dependencies.
   The emitted constructor must initialize independent states. Its
   emitted closure must check exhaustion, advance by the token byte
   length, update the captured slice and construct the next result.
   A host ABI shim may wrap the state and decode the result. It cannot
   implement any of those decisions. Trap both definitions separately.
   Interleave two iterators, call next twice after exhaustion, include
   empty input, multibyte identifiers, comments and malformed literals.
   Compare complete token streams with timeouts. Change a closure branch
   so a nonempty suffix ends iteration early. Require a changed output
   and native code, then revert. Check an escaping reference and a
   removed dependency. Preserve the three rejected lifetime mutations
   and ordinal, archive and capacity controls in `just lexer-audit`.
2. Keep the CPU typed data out of resolved runs. Check captures,
   adjustments, method dispatch, pattern fields, closure substitutions
   and output against independent stock and typed controls offline.
   Re-run the whole-library attempt. Count callable definitions,
   constants, opaque items, generic specializations and host code
   separately. Report the first missing obligation and refuse its
   artifact. Keep TASK-067 and TASK-068 open until the full checks in
   those tasks pass.
3. Use an unmodified, fingerprinted compiler package, lock and registry
   inputs. Verify the normal stock consumer, expected 16, Unicode case
   8, no-op, public BIAS change and a clean edited reference. Exercise
   the iterator API break and recovery on a separate path copy. Carry
   the closure edit through Cargo and undo it. Require a changed result
   and changed code beyond the build nonce, each matching a fresh build.
   Expect one lexer dispatch on clean and lexer edits, zero on no-op
   and BIAS rebuilds. Keep eight jobs, 16 release codegen units, default
   unwind and empty Rust flags. Disclose unsupported panic behavior.
   Trap constructor and closure in separate copies of the linked program.
   A stock client that outlives the source slice must fail against both
   stock and adapted metadata. Verify archive provenance and actual compiler
   work including adapter compilation and metadata. Compare empty-target
   stock, disabled, CPU and GPU with one warmup and three shuffled groups
   per process lifetime. Separate context setup and report cold totals.
   Include time through link and runtime of the generated program.
4. The audit's single-lane request kernel took 970 of 1,840 microseconds
   on one trace. Parallelize the work, including declaration checks,
   without host scheduling inside the region. Use the same images and
   arena bounds for each algorithm and a byte comparison for fixed
   layout. For concurrent variants use independently projected units
   ready together. Include submission delay, throughput, per-unit tail,
   memory use and actual overlap. A replay of multiple ready crates
   is separate from the observed Cargo dependency schedule. Use device
   timestamps within each stage for independent units and compare the
   throughput with a multicore CPU implementation.
5. Prioritize costs that can affect the complete build. In the audit
   a single cold GPU build took 847 ms and the program took 19.48 ms
   versus 356 ms and 1.72 ms stock. The previous optimistic budget
   of 10.12 ms assumed the earlier boundary across the entire graph.
   Recompute from fresh traces before inferring a possible 2× win.
   Compare source-to-publication cost with and without process reuse
   and measure generated instruction count, frame traffic and runtime
   separately. Keep the frozen 1.05 runtime and 2× build gates intact.

## Native whole-library acceptance

The [fused Cargo screen](hyp/evidence/E-098b6365-ff5d-4f0c-9e1d-15c08f2ecabd.md)
reached the real iterator after host resolution. It delivered one selected
unit per clean build. The warm GPU compiler spent 3.00 ms in its worker
inside a 77.96 ms request. Host projection took 17.11 ms and compilation
of the adapter and metadata took 41.97 ms. These are separate medians.
Paired clean speedups were 0.724× including startup and 1.193× steady,
with a steady program time ratio of 1.877. Retain the original thresholds.
The [eight-unit result](hyp/evidence/E-3c0c0263-106c-4f25-91e5-d1e754e44496.md)
starts with independent typed buffers. No equivalent opportunity appeared
in the four-crate Cargo timeline.

Use the [original stock THIR and QIN5](hyp/evidence/E-3be23011-6fdd-424b-87c9-b3a1bbb65be5.md)
in the diagnostic archive as a historical cross-check. Rebuild the
inventory from the current pinned sources. Assign each body to its
type-check root and count expressions by HIR owner. Count calls by
their enclosing body in the stock THIR inventory. Match identities
by resolved path, parent, declaration and source location across edits.

| Family in the original lexer | Bodies | Roots | Expressions | Calls |
|---|---:|---:|---:|---:|
| Fused iterator including the sentinel | 30 | 29 | 1,044 | 192 |
| Generated trait methods | 21 | 21 | 527 | 103 |
| Escape routines and strip_shebang | 23 | 17 | 619 | 122 |
| Whole library | 74 | 67 | 2,190 | 417 |

1. Start with the generated formatting method at owner 129, the first
   refusal of the current whole-library request. Include all generated
   implementations of Debug, Clone, PartialEq, Eq, PartialOrd and Ord.
   Distinguish compile-time assertions from emitted functions. Compare
   variant discriminants, payload field order, clone and comparison
   results and exact compact and alternate formatter output with stock.
   Test a changed declaration and a missing trait implementation.
   The device selects the fields, projections, dispatch and branches.
   Report every standard-library intrinsic and CPU shim.
2. Run the entire escape family with independent callbacks against
   stock. Check ordered byte ranges, errors, byte and char results,
   raw modes, Unicode and repeated mutable use. Check shebang removal
   and its negative cases. Require a changed callback result, a
   rejected alias or missing obligation, and a stock caller instantiating
   a generic that was absent when the library was built. A fixed callback
   ABI can demonstrate execution but cannot prove generic MIR export.
   Test callback execution in TASK-111. For both whole-module paths
   also panic after partial progress with unwinding enabled. Compare
   the caught panic, mutation sequence and exact drop counts. A trap
   or process abort fails this check.
3. For each boundary run all owners together. Verify the complete
   instance graph and exported MIR separately from body counts.
   Check drops, unwind edges, region constraints and invalid borrow
   locations against pristine rustc. Force missing dependencies and
   guard local providers after handoff. Count actual kernels, uploads
   and terminal results. Require no host query between GPU stages.
   Reject partial archives and mixed answers. Preserve the controls
   in [the iterator audit](hyp/evidence/E-8086e9b9-647d-4679-8ef6-361ea292314d.md).
4. Exercise a public change in an independent Cargo workspace and
   revert it. Check separate metadata-only and combined requests.
   Host rmeta serialization can use completed facts. A generated
   Rust adapter or stock reanalysis cannot satisfy that requirement.
   Trace required rows, allocations, definitions and exported bodies
   into a stock import. Record preparation, publication and runtime
   on GX10. Use the actual dependency schedule to bound the possible
   gain before escalating the suite. Keep TASK-067 through TASK-069
   open until their original delivery checks pass. Preserve the
   prerequisites for TASK-073 through TASK-076.
5. Use the same publication contract for both boundaries. Bind item
   paths, dependency identities and body revisions to each response.
   Track the opaque hidden type, lifetimes, captures, FnMut ABI,
   exported codegen and CTFE MIR and all reachable allocations.
   Reject missing or stale rows even after a body-only change.
   TASK-114 inventories the gaps for the iterator publisher.
   TASK-115 owns closing them for the whole library. Keep provider
   guards active through publication. Pin compiler and sysroot.
6. Freeze the combined rlib before generating a new generic caller.
   Use a clean Cargo target with only the published dependency.
   Trace the imported MIR and downstream CPU specialization, and
   identify a non-inlined native symbol in its linked archive member.
   Removing required exported MIR must break the consumer. Reject a
   caller that outlives the borrowed input. Check standalone rmeta
   separately against the corresponding stock emission mode.

## Research records

Use one directory per design under `candidates/`. Log compact samples and
retrievable trace locations and checksums in Hyp. Record a negative or
inconclusive result when warranted. Track actionable issues through the
Backlog CLI. The next design should address a measured part of the end-to-end
critical path.

## Whole lexer library controls

Start with the paired GX10 release checkout, synced and pinned inputs,
and `nix-shell`. Run each candidate in a fresh directory. Compare matched
release flags for the pristine downstream build, disabled fork and both
indexed workers. The workload is the frozen compiler package with eight
jobs, sixteen codegen units and unwinding. One warmup precedes three
randomized pairs in each series. Only one Cargo unit enters CUDA.

| Command | Expected result |
|---|---|
| `just lexer-library` | [Both library entries](hyp/evidence/E-fe68533e-4b89-4431-8832-47c1587ef511.md) produce a stock-importable archive. Removing exported MIR must break specialization. |
| `just lexer-quality` | [The same delivery](hyp/evidence/E-511213e7-94db-4555-b2c8-bf6c0cd7e74f.md) includes one extra GPU register pass before layout. Expect equal output despite changed code. |
| `just lexer-library-audit runs/<directory>` | [Replays](hyp/evidence/E-86063bba-227d-4872-8cfe-091e235bc67a.md) compare exact output under three sanitizer tools per policy. The directory is the output of either preceding recipe. |
| `just lexer-service` | [Native dispatch](candidates/lexer-service/) reuses the paired compiler drivers for the warm series. Keep setup and the one-shot cold series separate. |

The initial resolved checker returned unsupported code 95 on a conflicting
shared loan. The corrected inference and typed paths agree on E0502
at bytes 1030–1040 and E0499 at bytes 1035–1045 in the two isolated
unescape.rs edits. The original audit reported code 95 for an added Copy predicate and
an invalid static bound. The [loan experiment](candidates/lexer-loans/)
now checks this lifetime escape against the stock primary range. The
extra predicate and general lifetime inference remain open.

The GPU library supplies code behind four forwarding MIR bodies made
by the host. The exported metadata has one trivial constant and no
reachable allocations in that representation. Compare this with the
[stock inventory](hyp/evidence/E-54505087-8fec-4c56-8e76-938ac4cb19e5.md) before asserting
equivalence to original Rust MIR. A successful stock import alone cannot
establish identical instances, all loan lifetimes or control flow.

Use the [recorded service experiment](hyp/evidence/E-64bfd706-1133-4fce-aab3-eb68b09899a3.md)
to check times and startup attribution. One GPU service launch took
209 ms. The host comparison pool took 82 ms. External declarations
and the fingerprint build were separate setup at 308 and 417 ms.
The cold control ran one-shot compilers with the Python wrapper.
The warm comparison changed both dispatch and process lifetime.
Compare the same service on CPU to isolate placement.

| Steady release median | Stock | Disabled | Resolved CPU | Resolved CUDA | Typed CPU | Typed CUDA |
|---|---:|---:|---:|---:|---:|---:|
| Empty target, ms | 395 | 402 | 262 | 262 | 266 | 264 |
| Median paired speedup | 1.00 | 0.98 | 1.57 | 1.51 | 1.51 | 1.49 |
| Single implementation edit, ms | 318 | 351 | 188 | 222 | 252 | 237 |

For offline comparison, follow the [parity replay](candidates/lexer-parity/).
Extract the [typed module](hyp/evidence/E-d544814b-7bd4-4d7d-8ec0-6ce72bd631fc.md),
[resolved module](hyp/evidence/E-ea7f4eba-aa85-4544-b230-d4cc055ab381.md) and quality archives
into the corresponding directories there. Extract the additional
[unwind MIR and replay output](hyp/evidence/E-fda72271-eddc-42c7-a9da-adb850e99928.md)
under `runs/`. The comparison checks 198 local dependencies and 71
statically reachable private functions. The two optimized callers emit
34 stock lexer instance rows and zero using the shared callback ABI.
Individual outcomes remain unpaired at 142 of 220 stock switches per
MIR phase. Keep original parity and expansion prerequisites open.

## Whole-module scheduling and original compiler parity

Use the full resolved and typed workers above as separate baselines.
The target is still the frozen suite. A speedup for independent packets
only applies after all packets are ready.

1. For the parallel schedule, submit independent source revisions with
   distinguishable object hashes and edited behavior. Put a bad borrow
   next to a valid module. Check each outcome and each sealed terminal
   object against a serial submission, then import from stock rustc.
   Report first-ready through last-publication time, per-request wait,
   memory, launch count and simultaneous progress using device timestamps.
   Repeat with identical work on a CPU pool and a single GPU stream.
   Compare width one with the original worker before attributing gains
   to grouping. The ordinary compiler package has only one eligible unit.
2. Trace the remaining 142 switches by source location and successor
   including default and unwind paths. Compare normalized stock and
   native CFGs and identify every collapsed temporary. Compare active
   loans before and after each location using the original compiler
   dataflow as an independent oracle. Distinguish entry, issuance,
   end-of-region, overwrite, reborrow, move and invalidation. Supply
   no stock liveness, resolved regions or incoming loan sets to workers.
   Test a use after reborrow, a valid last use before mutation and a
   conflict through a branch. Preserve compiler diagnostic locations.
3. Record instance paths, enclosing and concrete substitutions, origin
   of each MIR body, promotion and allocation. Reject a missing reference
   even when the edited program happens to print the same tokens.
   Compare downstream mono collections with matched optimizations.
   Recover all 34 original lexer rows or explain individually how a
   pinned upstream transformation accounts for the difference. Keep
   exact parity false on any difference. Count imported CPU work and
   device-generated definitions independently. The 35 optimized MIR
   rows and 53 reachable allocations are comparison points for the
   original combined build, not constants to insert in a worker.
4. Revisit the original import, clean checkout and Cargo edit gates.
   Keep the measured program runtime and 2× build rules. Retain the
   typed control even if the resolved entry wins on latency. Expand
   to itertools only after the original acceptance checks are met.

Use the same kernels for serial, per-unit stream and grouped runs.
Plot or tabulate the first tested width faster than each of serial GPU
and the CPU pool, allowing no crossover. Repeat a partial group with
staggered arrivals. Keep instrumented block times separate from latency
samples. Force a crossed response even between two valid requests.
Track the critical path through publication and linking independently
of time from admission through terminal device transfer.

Deliberately redirect one switch and remove a loan kill in copies of
the diagnostic data. Both changes must fail the comparison. Report
unmatched executable points in both directions. Similarly exchange
an enclosing generic argument while preserving cardinality. Compare
allocation contents, promotion and relocation targets structurally.
A matching count or printed type name is insufficient.

From a clean checkout restore the pinned fork and record tool hashes,
flags, cache condition and actual rebuilt units. Hold launcher and flags
fixed when changing process lifetime. Repeat edits from identical primed
states. If a candidate cannot integrate, run the last working pair with
all failed admissions stated separately. No partial result qualifies
the full coverage or speed gates.

Both policies must diagnose the original invalid lifetime fixture.
Code 95 leaves that check open. Use one identity and CFG mapping for
generic reconstruction and the loan comparison. Check standalone rmeta
separately from combined rlib. Recheck width one against the matching
CPU service after integrating both changes.

### Reproducing the loan checks

Run the [three GX10 recipes](candidates/lexer-loans/) after syncing
and pinning the compiler pair. Keep the following results separate.

* `just lexer-loans-native` checks both entry policies, with thirteen
  inputs including E0596 and the opaque iterator escape. Require the exact
  primary source range and no output on each rejection.
* `just lexer-loans-alignment` observes typed masks in a separate replay.
  The original THIR dump is mandatory. Require all 73 executable owners,
  6,054 NLL locations, 310 origin records and 417 calls. Only active sets
  at issuance and calls are compared to the native graph. Ten changed
  functions use source coordinates for the call comparison.
* `just lexer-loans` checks every entry and exit on the stock CFG and
  detects omitted scope kills. It consumes upstream facts.
* Follow the [switch replay](candidates/lexer-loans/switches.md) for all
  220 decisions in each MIR phase. Keep the raw unpaired edge and test
  the infeasibility argument by redirecting the guard.

The [active-set comparison](hyp/evidence/E-ba4b4836-355a-408e-bf88-3e4340c13dde.md)
leaves 5,327 stock locations and 10,674 native instructions outside the
loan checkpoints. Repeated source spans can conceal differences in loan
identity. These remain open alongside original generic specialization.

## Native consumer and original places

The [clean Cargo replay](hyp/evidence/E-752b458f-4ab0-4f4a-8206-46deda4698eb.md)
selects only the lexer. Use its [clean checkout recipe](candidates/lexer-replay/)
and [receipt checks](candidates/lexer-audit/) as controls. The following
ratios are medians of three paired release trials after warmup. Reader setup,
the dependency pin and steady pool startup were measured separately.

| HIR entry | Fresh vs stock | Steady vs stock | Steady vs same CPU | Program time vs stock | Projected steady gain with lexer service free |
|---|---:|---:|---:|---:|---:|
| Resolved | 0.740× | 1.402× | 0.949× | 2.034× | 1.864× |
| Typed | 0.737× | 1.274× | 0.965× | 2.044× | 1.882× |

The last column subtracts the full measured service interval while holding
other work fixed. That projection leaves another 14.4 or 10.4 ms to remove
for 2×. It does not predict the schedule after changing the consumer.
The [eight-library workload](hyp/evidence/E-afac205b-bf99-4f12-8748-5aff1542098f.md)
has independent work that the Cargo graph cannot supply.

1. Select the real consuming binary as well as its dependency. Require the
   actual compiler package, source, flags, archive and ELF inputs from Cargo.
   Keep the pristine client and pristine archive as separate controls.
   The paired fork's executable selector needs its own pinned upstream
   metadata session. Verify the absolute pristine sysroot and dependency
   identities. Reject wrong pins and preserve default fork isolation.
   Exercise the same selector with the LLVM backend as a separate control.
   Measure host type checking, MIR preparation, mono collection, scheduling,
   native code emission, publication and linking at their actual boundaries.
   Any later entry after CPU MIR must stay separate from the HIR coverage
   count. Reject any selected unit falling back to LLVM. Demonstrate native
   execution in both units with traps in disposable copies. Verify Unicode,
   missing arguments and panic exit. Force a second untimed panic after
   acquiring the input to observe cleanup. A missing or stale consumer
   object must fail even when the lexer succeeds. Observe live GPU contexts and
   transfers. Distinguish dependent units from simultaneous kernels.
2. Recover the actual places used in borrows and assignments. Follow the
   pinned rustc MIR builder and borrow checker. Give each native place a
   base local and ordered projections, each event an owner and CFG position.
   Compare to an independent stock dump only after native execution. A
   collapsed sequence needs an explicit rule and a proof that no omitted
   operation changes the observable loan, value or successor. Keep the
   original and normalized counts. The 77 excess occurrences among repeated
   origin keys need distinct identities. Every unpaired point without a
   verified normalization remains a mismatch. Require failure on equal-span swaps,
   wrong projections and lost kills even when aggregate counts match.
3. Reuse this mapping for the original metadata work. The
   [device export](hyp/evidence/E-0a5c1a13-4313-4453-a201-cfc535ab3cee.md)
   agrees on body inventory, string content and selected substitutions.
   Its sidecar never reached the stock reader. Require stock imports of the
   original bodies and both consumers before crediting full publication.
   The [instrumented checks](hyp/evidence/E-89caea08-c099-4421-860c-0e685b084b15.md)
   establish reproducibility on those inputs only.
4. Repeat the clean journey with a real change in native coverage and
   identical launchers across process lifetimes. Add a consumer source
   change to the library edit and API repair. The consumer-only edit must
   rebuild just that binary. No-op builds must issue zero worker requests.
   Compare both edits with clean edited references. Treat the three-pair
   screen as exploratory. Use the same frozen suite and program-time
   gates before making any recommendation. Keep itertools and the larger
   dependency graphs deferred until the original prerequisites pass.

## Original runtime MIR and concurrent Cargo builds

The [combined replay](hyp/evidence/E-6ad3d8eb-1a27-4add-bbbd-865f25e6c87b.md)
runs the frozen four-unit identifier benchmark. Three measured pairs gave
1.489× and 1.496× warm speedups against pristine rustc for resolved and
typed input, 0.975× and 1.019× against matched CPU. Fresh process totals
were slower than pristine. The generated programs took 2.336× and 2.380×
the pristine runtime. Even if both worker intervals were removed, with
everything else held fixed, the [paired projection](candidates/compiler-audit/replay.py)
leaves 56.2 or 55.5 ms to save for 2×. The
[artifact audit](hyp/evidence/E-bdf4cc47-8d3e-495f-b8dc-ea682193aa38.md)
covered actual linked programs and failures. The four CPU forwarding
bodies still displace the original generic implementation. Keep the
original library requirements and itertools admission unchanged.

The [independent program experiment](hyp/evidence/E-df48f795-fd4c-445e-830b-2139bdab019d.md)
replays Cargo arguments in separate processes with prebuilt libraries.
Each trace covers 64 compilations with six kernels each. On eight streams,
peak simultaneous kernels from different programs reached seven for
prepared input and four starting from Rust source. Those peaks lasted
16.384 and 12 microseconds in total. Overlap occupied 70.0% and 7.8% of
kernel-active time respectively. Preparation spreads the arrival times.
A serial control peaked at one. The paired width-eight result from source
was 1.072× versus pristine and 0.981× versus the indexed CPU backend.
Keep dependency publication and process startup in the next Cargo test.

1. For the [original exports](candidates/lexer-instances/instances.md),
   derive **executable** MIR from the native compiler's own facts. Require
   all locals and operand types, normal and exceptional successors,
   projections, instantiated calls, discriminants, closure captures and
   referenced allocations. Compare against pinned stock imports after
   compilation. A diagnostic pass may normalize indices and prove
   equivalent straight-line segments. Preserve raw differences, and
   fail on any unexplained semantic change. Exercise one real source
   change and one invalid borrow under both entry policies. The encoder
   can intern and serialize completed results. Neither stock bodies nor
   their printed forms are compiler inputs. A private reader alone cannot
   establish successful generic publication.
2. Use a separate supplemental workspace with eight independent real
   Cargo consumers. Hold Cargo jobs and dependencies fixed while varying
   service concurrency. Count units actually ready at each dispatch.
   Compare a serialized service to concurrent streams using the same
   code. Measure the overlap of distinct requests with CUPTI separately
   from the timing series. Require a trace of the actual Cargo build.
   An isolated dependency chain cannot establish independent overlap.
   Check the produced binaries and their dependency hashes on every path.
   Keep the [clean replay rules](candidates/compiler-replay/README.md)
   for no-op, leaf edits, API break and recovery. Trace quality and costs
   for all consumers. Never include these generated variants in the
   five-package confirmation statistic.

## Tenfold end-to-end target

Keep the original 2× milestone and apply the same confirmation rules at
10×. The [observed budget](candidates/compiler-budget/README.md) shows that
even free device requests on the original schedule would miss both. Use
three paired samples after warmup to reject or prioritize candidates. These
screens cannot establish a suite win.

* For a direct executable, feed identical Rust files to all compilers.
  Freeze the generator, seeds, graph size and settings before measuring.
  Keep all computed leaves reachable from runtime inputs. Compare complete
  numeric outputs for different arguments, including an unseen argument.
  Require a wrong branch or modified operand to change behavior. Inspect
  entry, load bounds and permissions, resolved calls and any imports. Source
  outside the supported language must fail without an executable.
* Record the entire source-to-final-file path under Cargo, including
  dep-info, driver selection, freshness and the full cost of linking.
  Charge cold service readiness. For persistent trials show startup
  separately. Test invalidation after editing one binary, breaking a
  callable signature and repairing it. Check physical work independently
  from replayed Cargo stderr. Show the matched native CPU schedule and
  serialized GPU comparison. A special linker or runtime changes the
  compiler configuration. Attribute only the difference from the matched
  CPU implementation to GPU execution.
* The direct path is a supplemental experiment. The frozen graph still
  needs Rust metadata. For [runtime MIR](candidates/lexer-runtime-mir/README.md)
  require original local, closure, substitution and allocation identities
  in compiler memory, query tripwires and a stock import before claiming
  publication. Never use pristine MIR or an existing application artifact
  as a compiler input.

### Cold service and original lexer exports

* Timestamp service launch, readiness, Cargo launch and Cargo exit on the
  same monotonic clock. For a cold trial start with an empty target,
  fresh process and empty discovery directory. Charge the interval from
  the first launch to Cargo exit once. Report shutdown, queued time,
  reservation and observed memory separately. Match discovery and
  concurrency on CPU, retaining eight CPU jobs and the previous GPU and
  serialized controls. Save raw paired trials and profile actual CUDA
  overlap separately. Reject a bad slot, a stale ELF or a leaked process.
  The 140 ms screen covers only the generated eight-bin application.
* Inspect standalone metadata for stock type checks. Test execution from
  an isolated combined library. Check the original required constants,
  promotions, mentioned items and MIR phase transitions. Removing a
  required body must be detected. Reconcile all original client instances
  including parent substitutions. Preserve failed admissions for review.
* Repeat the real package from a clean checkout with pinned stage 1 tools.
  Require both entry policies, stock and disabled controls, zero requests
  for no-op, a client edit, a broken dependency API and a repair matching
  fresh edited builds. Screen with three pairs, then confirm promising
  results with the PRD protocol including the runtime bound.

### Scaling the compiler and consuming original metadata

* Keep the eight-bin input as an anchor. Register larger source graphs
  and their generator in Hyp before measuring. Count fresh Cargo targets
  independently of worker requests. Report the first and last completion,
  launch through exit, completed bodies per second and queue depth. Test
  identical files and flags with stock, indexed CPU at four and eight slots,
  serial GPU and packed GPU. Record actual simultaneous kernels by request
  in an untimed trace. Include the first CUDA context in cold builds.
  At fixed jobs, increasing target count increases available work. Measure
  concurrency separately. Hold memory layout and slots fixed when
  serializing the device. Report when no crossover was observed.
* For the real compiler package replay the original metadata path. Verify
  which crate emitted each selected symbol and which object the link used.
  Trace the scanner, cleanup and user output through the consumer. Charge
  every compiler startup, application input projection, dependency barrier,
  metadata import and system link. Use three randomized paired groups
  after a warmup for each screen. Measure uninterrupted wall time from
  the first required service or Cargo launch through Cargo exit. Use
  interval unions only for attribution. Profile linker time independently.
  Dependent units can execute serially even in a shared CUDA context.
* Keep the pinned Rust programs unchanged. Compare complete instance keys,
  substitutions, allocation sites and diagnostics in independent stock
  processes. Extra instances count as differences. Reject redirected calls,
  omitted dependency work and stale edited products. Keep rejected cases
  in the record. Only the frozen five-package protocol permits a suite claim.
  The 10× goal requires the same paired confidence and runtime gates as 2×.

### Real native executable linking

[The offline replay](candidates/throughput-audit/README.md) verified that
the real lexer and consumer run in sequence. The system linker took
43–60 ms in the separate instrumented runs. That already exceeds a tenth
of the stock package wall. The two CPU dependency builds, Rust metadata
and driver startup also count. The generated bins have no equivalent
library or unwind obligations.

* For a new runtime, start from the pinned sysroot and ordinary platform
  startup objects. Identify dynamic dependencies and allocator symbols.
  Charge runtime construction on first use and report it separately when
  reusing toolchain assets. A prelinked application, stock application map
  or previous target directory must never provide an input to a fresh build.
* Compare the same objects and runtime under a system linker, the indexed
  CPU linker and CUDA. Measure object replay separately. Require real
  loader execution, distinct runtime inputs, panic propagation and cleanup,
  positive entry and call evidence, and a negative relocation or dependency
  control. Account for file permissions, load segments, relocations and
  dependency sizes. Never count a changed runtime as the frozen control.
* Profile generated code with the frozen program runtime check and a
  longer diagnostic run. Separate lexer and consumer effects. Verify a
  new target, independently primed edits, stale dependency rejection,
  repair and unchanged rebuild. Retain the original system link as a
  control. Attribute only the difference from a matched CPU path to CUDA.
* Verify the loader's actual library and allocator bindings from a fresh
  directory with the environment library path removed. Check the original
  program and a separate forced panic after acquiring input. The latter must
  print one cleanup marker. Verify the pinned linker, wrappers and runtime
  objects by digest.
* Compare stock and native lexer and consumer code generation independently
  wherever the ABI permits. Hold linker, runtime, inputs and flags fixed.
  Use three randomized groups after warmup for screening. Report any missing
  combinations. A runtime claim still requires the PRD confidence bound.

### The four-unit build graph

The resolved CUDA replay in E-c323c5c8 took 194.1 ms warm. A tenth of
the paired stock median is 36.9 ms. Cargo did not dispatch the first two
units until 49–53 ms after starting the wrapper path. That includes more
than the toolchain probes. The CPU implementation of the
same compiler took 189.0 ms. Measure where the wall goes before attributing
any change to CUDA.

* Use the original release package and pinned offline Cargo with eight
  jobs. Capture elapsed time to first compile, readiness and actual work
  per dependency, publication, consumer and final link. Include overlapping
  intervals once. Record host preparation, metadata, dispatch and all
  transfers. Separate isolated traces from timed samples.
* Verify source-free discovery hits against fresh compiler responses. Run
  the same discovery policy with the pristine compiler and matched CPU
  workers. Keep ordinary stock builds as the external denominator. The
  first request pays for every populated cache. Reuse only toolchain facts
  on clean trials. Never persist application code, IR, tables, identities
  derived from an earlier build or Cargo products between clean targets.
  The historical PIE control used a preliminary stock build to identify
  Unicode. Report that setup separately in discovery comparisons and keep
  that control labeled as prepared. Derive new graph identities from actual
  compiler outputs during the timed build. Admit independent dependencies
  concurrently and verify neither was forwarded to stock rustc.
* Require a real response for each selected crate. Follow the actual
  unicode-xid symbol and bench-input constant from source into a stock
  client and the final program. Change each input separately. Check exact
  rebuilt units and output, fresh no-op, invalid input and repair without
  restarting services. Keep registry files untouched. An editable local
  dependency is a separate diagnostic graph.
* Count concurrency from intersecting kernel execution intervals for
  different units in one context. A queue of pending jobs proves no
  overlap. For one kernel serving several targets, require per-target
  work records and report batching separately. Divide eight Cargo jobs
  across the whole batch. Report latency per fresh target and batch makespan
  separately. Check each target against its own stock result and reject
  stale, swapped and cross-target publications. Verify cleanup on unwind
  and executable quality independently.
* Compare prior native placement, serial and concurrent CUDA and matched
  CPU workers on GX10. Use three randomized groups after warmup for the
  exploratory screen. Charge service startup through Cargo exit for cold
  trials. Preserve the unmodified five-package suite and confidence gates.
  A faster dispatcher, changed runtime or quicker host compiler buys wall
  time but does not demonstrate a GPU execution advantage.

### Measuring GPU parallelism and time between requests

Use the four-unit replay at 94bce4b as a control. E-6ab7012f measured
420.244 ms warm for resident CUDA, with 19.732 ms in the worker and
131.002 ms before its first request. The matched CPU took 346.391 ms.
An independent trace recorded 52 kernel launches with no overlap.
Keep three questions separate in the next experiments.

1. **Can the GPU process the original source faster?** Keep the full
   684 and 800 Unicode ranges. E-ff32725a changed the number of tokens
   and output bytes even though the upload stayed fixed. Use shortened
   inputs only to diagnose scaling. Compare serial and parallel GPU
   implementations and the same algorithm on CPU. Verify unchanged
   source bytes, picked files, emitted data, library calls and rejected
   inputs. Time the entire resident request including scratch preparation.
2. **What delays the next GPU request?** Reconcile unprofiled monotonic
   timestamps from process start through Cargo exit. Count concurrent
   intervals once. Record host projections, metadata publication,
   process launches, queuing and waits separately where observable.
   Cold trials include service startup and discovery misses. Steady trials
   start in fresh target directories. Check a fresh worker and two live
   clients, with stale receipts, a failed dependency, recovery and edits.
   Reuse of immutable compiled products is confined to edit experiments.
3. **Which compiler work runs on the GPU?** For raw-source experiments,
   log the complete input inventory and trace any CPU syntax, typing,
   MIR or code generation. Check edited source and diagnostics against an
   independent stock build. Report the first unsupported construct and
   count its dependents. Keep host-projected builds as separate controls.

For each timing screen, run three shuffled paired groups after warmup.
Compare unwrapped stock, equal discovery rules, matched CPU and CUDA.
Use a separate Nsight trace to report kernel time, overlap, launch
dimensions and transfer direction. E-f9fbe50d gives launch limits only.
Report mapped accesses separately from explicit copies, including the
scope of startup transfers. Repeat Cargo-capable paths with eight fresh
targets sharing the same job budget. Check scaled executable runtime
against the release control. Before a build or runtime verdict, freeze
the selection and run at least ten balanced randomized pairs on separate
fresh trials. Bootstrap paired ratios as specified in the PRD.

### Separating host placement from CUDA compilation

The two clean screens E-23cbae3c and E-5405a85e disagree on a small
one-target advantage. In the latter, CUDA took an extra 9.2–9.6 ms
inside the worker on every measured pair. The apparent gain came from
less elapsed time outside the worker. Use these controls for the next
native compiler experiments.

* Keep ordinary stock as the external reference. For attribution also
  run stock, matched CPU and CUDA on the same eight CPUs at both widths.
  Record allowed CPUs, capacity and clock limits, and sample actual
  compiler child placement during an excluded warmup. On GX10 the
  higher-capacity set in E-6217bc10 was 5–8 and 15–18. Recheck the
  hardware before reusing those numbers. Keep the executable runtime
  measurement on a common core and outside the build interval.
* Record available memory, swap, system load and Linux memory pressure
  totals before and after each trial. E-cb5a81bc saw sustained stalls
  with multiple resident variants. Preserve all samples and repeat the
  same comparison with only the required workers resident. Do not mix
  pressure regimes or infer a GPU gain from one stressed control.
* Charge startup through Cargo exit for each cold group, including the
  first toolchain queries. For TASK-184 onward the four paired groups
  below supersede earlier three-group screens. Report through-close time
  separately. At eight targets compare through the last Cargo exit and
  report individual target latencies. Subtract the union of request
  intervals once. Outside-worker time includes host scheduling and waits.
* In E-5405a85e, four threads placed all 200 lexer kernels on one stream.
  Count independent simultaneous work from intersecting kernel execution
  intervals and identities. For grouped grids verify each block range
  and its actual request independently. Track per-slot scratch ownership
  through producer completion, consumer visibility, cancellation and
  reuse. Reject a duplicated nonce even when total work counts agree.
* Separate raw source, resolved inputs, metadata publication and original
  MIR parity. The raw candidate in E-78e7a5e1 found all 74 owners and
  typed zero. Preserve the first rejection and the number of dependent
  owners, and keep successful variants independently runnable. Verify
  claims of removed host work with provider and session counts. Retain
  the original import, cleanup, source edit and quality gates.

### Can a wider GPU compiler boundary change the build time?

Run `just graph-bulk-audit` from the Nix shell to reproduce E-4c7817c5
and E-f67b6029 offline. The warm GPU pipeline spent 10.17 of 142.09 ms
inside worker requests at one target. At eight targets the corresponding
intervals covered 34.87 of 195.20 ms. Removing that work and keeping
dispatch gaps and host costs fixed leaves an estimated 131.97 and
184.18 ms respectively. Overlapping worker requests can run off the
critical path. Recompute the dependency schedule after any change to
that boundary. Keep measured time and modeled savings separate.

* **Prove where the work ran.** Trace original files through projection,
  inferred types, MIR, machine code, metadata and link. Compare the
  same representation on CPU and CUDA. Audit actual host sessions, opens,
  request bytes, device writes and imported answers. Change a previously
  unseen declaration and its caller. Reject a stale dependency, duplicate
  request and crossed publication while a valid sibling still completes.
* **Distinguish elapsed time from utilization.** Record complete kernel
  intervals and queue depth for distinct Cargo graphs. Verify which
  lanes or blocks actually processed compiler data. Keep hardware
  counters separate. E-b2220c3e records denied counter access on GX10.
  Preserve the diagnostic when unavailable and label occupancy unknown.
  Exclude instrumented runs from wall comparisons.
* **Test the explanation.** Shorten a measured host stage or move it
  into the resident compiler. Charge replacement work, serialization,
  communication and startup. Repeat ordinary discovery and identical
  discovery caching on both processors. Freeze candidates and inputs
  before timing. Use one excluded group followed by four shuffled
  comparisons in reversal pairs at one and eight targets. Show all
  differences, executable quality and unsupported packages. Keep the
  PRD confirmation rules for any proposed win.
