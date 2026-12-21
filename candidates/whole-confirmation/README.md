# Whole-library Cargo confirmation on GX10

Follow the [release bootstrap](../crate-batch/README.md#measurement),
[frozen corpus](../../benchmarks/README.md) and
[shared compiler setup](../whole-batch/README.md). Use the project Nix
shell on both hosts. Stage new inputs before running `just sync pin-inputs`
locally. Run `just whole-confirmation` on GX10 with no other test jobs.
The recipe builds the matching worker and client and prints a fresh
`runs/whole-confirmation-*` directory. A failed trial stops the run and
retains its logs.

## Policy and clocks

[The driver](confirm.py) implements the preregistered TASK-045 comparison.
Every compiler uses eight Cargo jobs and the default frontend schedule.
The four graphs without selected crates run pristine LLVM and the disabled
release fork. Their disabled measurements enter both suite estimates once
each. No worker runs on those graphs.

The compiler package also runs the matched fork with the selected
non-generic entry points materialized through LLVM, and the same fork
with a two-slot GPU service. A fresh GPU service starts before Cargo,
initializes concurrently with it and exits after linking. Its full wall
time enters the cold ratio. The client, CUDA context, queueing, startup
and shutdown are included. The separate persistent comparison uses new
pristine trials and one prestarted service across eleven clean compiler
builds including the excluded warmup. Its per-build clock measures Cargo
through exit. Service start and stop times are recorded separately. Its
total lifetime also includes intervening stock builds and verification.

The GPU handles two full libraries, `unicode_xid` via
[GPU6](../whole-instances/README.md) and `rustc_lexer` via
[GPU7](../whole-lexer/README.md). The host supplies the compiler frontend,
monomorphization inventory and type facts, concrete lexer MIR, metadata
and archives. It builds `bench_input` and the executable and links the
result. The libraries are dependency ordered. Their service shares one
CUDA context and has two host threads. CPU and GPU settings differ in
the selected worker and associated processes. No flat CPU implementation
supports these formats. Ratios compare complete configurations. The
raw-source object compiler and generated HIR workloads are separate
experiments.

## Checks and reporting

Every release trial starts from a fresh workspace copy and empty target.
Before sampling, the [Cargo checks](../whole-cargo/check_cargo.py) capture
direct reference objects, prove that a correct output with one missing
dispatch fails validation, reject stale replies, exercise same-target
backend changes and compare both release edits to clean builds. The
selected dev profile is rejected because debug information and overflow
checks are unsupported. No selected incremental timing is inferred.
For the other four packages, `developer.jsonl` contains paired clean dev,
no-op, leaf and public edit timings from separately primed targets.

Outside the timing window, each selected GPU build reconciles both
library objects byte-for-byte, physical nonces, request and response
fingerprints and invocation timestamps. The linked binary runs the frozen
case and extra Unicode cases. Trap probes check its three native entry
points in separate executable copies. The checks repeat for matched LLVM
where applicable. Captures and profiles never enter timed samples.

The release records in `cold.jsonl` and `warm.jsonl` retain order, timings,
CPU use, memory, object and binary identities, and native execution samples.
Each group has one excluded warmup followed by ten balanced randomized
rounds. [The reducer](../../tools/confirmation_report.py) takes the paired
median of pristine divided by contender, and the equal-weight geometric
mean of package medians. It resamples pairs within each package 10,000
times for 95% intervals. Program latency is the median of eleven checked
launches after a warmup, including process startup and Python output
validation. Its ratio is contender divided by pristine. Short processes
can have large relative timing noise. The PRD gate still uses the upper
95% bound of 1.05. `results.json` reports single-process peak RSS for the
Cargo family, executable and text sizes. Cold daemon RSS and reserved
device and pinned memory are in each cold row's `service` field. Persistent
service totals and receipts are in `persistent.json`. These peaks need
not occur at the same time.

[The schedule model](selected_model.py) retains all Cargo dependency edges,
early metadata releases and observed disjoint execution. It removes the
union of eligible MIR, mono and backend events only on the two selected
crates, then separately sets the entire selected units to zero cost.
These optimistic models include work the host still performs. The
trace epoch is Cargo’s UTC build start from the timing report. Its
nanosecond timestamp must be inside the observed process interval.
Cargo rounds unit starts and durations to centiseconds. Intervals outside each
reported unit are clipped. Every selected LLVM object emission interval
must overlap its Cargo unit within the 10 ms rounding tolerance. Neither estimate predicts exact wall time.
For the other four packages at parity, `compiler` alone would need 32×
for the five-package suite to reach 2×.
