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
[setup instructions](README.md#run-the-whole-crate-checks) for prerequisites. Keep the Cargo profile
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
  with no other jobs from this project. Follow the [setup](README.md).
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

## Research records

Use one directory per design under `candidates/`. Log compact samples and
retrievable trace locations and checksums in Hyp. Record a negative or
inconclusive result when warranted. Track actionable issues through the
Backlog CLI. The next design should address a measured part of the end-to-end
critical path.
