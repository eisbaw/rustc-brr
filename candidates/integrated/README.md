# Integrated Cargo confirmation on GX10

Hyp `H-a432aed0` freezes the workload policy and `P-0f067758` defines
the outcome. The [suite](../../benchmarks/README.md) fixes the five
packages, arguments, edits and build settings. This experiment targets
fork `4b0cdece6`. Preserve the same [performance builds](../crate-batch/README.md)
and [Nix environment](../../docs/gpu-experiments.md). Sync and pin the source inputs
from the local Nix shell. On GX10 inside the project Nix shell run

```sh
just prepare worker batch
just confirmation
```

The runner rebuilds the flat reference, then prints a fresh directory
for each phase in order. Supply all four paths to the reducer.

```sh
just confirmation-report "$release" "$warm" "$profile" "$developer"
```

Individual phases can be run with e.g. `just confirmation profile`.
Keep failed runs and record reasons for repeating them. Mixing compiler,
worker or measurement versions invalidates a comparison.

## What runs

All invocations use eight Cargo jobs. The control and unselected fork
use their default frontend pools. The integrated fork sets
`RUSTC_GPU_FRONTEND=8` inside the rustc pool and Cargo jobserver.
Keep the same native host affinity. Eight is a Cargo token budget.
Additional threads such as the CUDA driver, one daemon service thread,
its waiting main thread and a short-lived client are outside that budget.
The experiment does not enforce a machine-wide limit of eight threads.

The integrated candidate leaves ranked checking and parallel packing
disabled. The frozen selection is `rustc_lexer::is_whitespace` in
`compiler`. Only this graph starts a service. Other workloads exercise
the same frontend setting with zero GPU activity. Their timings are
shared between the cold and warm tables. Driver work, other definitions,
build scripts and linking stay on CPU. The standalone MIR dominator
replay is separate.

* `release` measures pristine, unselected fork and contender. On
  `compiler` each round also includes the frontend-only fork, matched
  LLVM with the same no-inline selection, and a one-thread flat worker.
  A one-slot stream server starts after the candidate clock begins.
  Its socket listens while CUDA initializes concurrently with Cargo.
  The clock ends after server shutdown. The sample also records the
  nested Cargo interval. Other timings use Cargo invocation to exit.
* `warm` repeats the selected package against pristine with one
  persistent CUDA context and independent clean targets. Service setup
  is separate. Measured stream services use block scheduling and parallel
  interference rows. Marker, service version, successful dispatch count,
  archive bytes, call relocation and native outputs are checked.
  The initial one-shot CUDA capture supplies the object reference shared
  by flat and stream workers.
* `profile` runs a separate release build per package with an initialized
  daemon. This diagnostic enables prep telemetry, self-profiling, Cargo
  timings and verbose compiler invocations. It validates pool size,
  packing and linked units. [Report code](../../tools/report.py)
  partitions overlapping intervals once and models removal of selected
  events under the observed schedule.
* `developer` compares pristine and the CPU-only portion for each
  supported package. Each no-op and edit uses a separately primed target.
  The excluded warmup checks both edits against clean references. The
  selected rlib requires disabled debug information, incremental and
  overflow checks. The runner requires an explicit rejection in dev
  before excluding that graph from developer timings.

One excluded warmup precedes ten rounds. Random permutations and their
reversals use seed 520023. Executions are outside Cargo timings. Each
native runtime sample is the median of eleven checked process launches
following a checked warmup. These short runtimes include process startup,
Python invocation overhead and scheduling noise. Interpret the upper
confidence bound conservatively. Peak RSS is the largest process peak,
with service resources reported separately.

[The reducer](../../tools/confirmation_report.py) uses 10,000 resamples
of pairs within packages. Build ratios are stock divided by contender.
Runtime ratios are contender divided by stock. Mode-specific
`relative_to_candidate` divides that mode's time by the contender's.
Use the equal-weight geometric mean and its 95% lower bound for the
2× gate, and per-program 95% upper bounds for the 1.05 runtime gate.
