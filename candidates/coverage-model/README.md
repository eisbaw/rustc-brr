# Cargo coverage and native quality on GX10

Run `just coverage-model` alone in the GX10 Nix shell after
[preparing both compilers](../../docs/gpu-experiments.md#run-the-whole-crate-checks).
This diagnostic requires measureme, Nsight Systems and the registry inputs
used by [whole-batch](../whole-batch/README.md). Keep the original
[confirmation](../whole-confirmation/README.md) for clean build speed and
checked-process latency. A profile cannot substitute for either gate.

## What the schedule measures

Each `runs/coverage-model-*/stock.json` includes all five clean release
profiles. An exec wrapper records the package version, name and rustc PID
during diagnosis so concurrent build scripts cannot exchange profiles.
Match these PIDs to crox link events and Cargo artifacts. Use Cargo's
reported UTC build start to align unit offsets and process launch to exit
for the denominator. The 10 ms rounding allowance applies only to clock
checks. Clip work at unit edges and retain startup and trailing gaps.
`partition_us` assigns each slice once using [stage order](schedule_model.py),
including gaps with no recognized label. A unit partition describes that
unit's duration. Summing overlapping units overstates wall time.

[Replay](../../tools/report.py) preserves Cargo completion and metadata
edges, observed disjoint order and idle gaps. Remove eligible events by
union before each release. The eligible set includes lower, mono, MIR
optimization, LLVM and object emission, including work nested within those
queries. This explains why a modeled backend cut can exceed the sum of
exclusive backend stage times. `marginal_us` removes one entire Cargo unit
while holding the other units fixed. Marginals cannot be added within a
graph. Rank registry libraries and proc macros in generic and derive-json
by decreasing marginal, then ascending graph, package ID and target.
TASK-055.02 locks the first complete result. Later runs retain their own
rankings as a sensitivity check. `plus_winner` removes only that run's top
unit in its graph in addition to the selected pair in compiler.
`uniform_compiler_fraction_for_2x` solves for the fraction of all rustc
unit durations that must disappear for a simulated 2× equal-weight suite
geometric mean. Build script execution stays fixed. All these cuts assume
zero replacement cost and fixed contention. This describes one schedule
at centisecond Cargo resolution. A different optimization or schedule
can require a different fraction.

`physical.json` is a separate instrumented compiler build using a prestarted
two-slot service. It binds both physical requests to the matching worker
call inside the rustc profile, and archive members to the returned objects.
The GPU6 unicode-xid and GPU7 rustc_lexer libraries still depend on CPU
frontend, MIR and metadata. The host builds the other units and links.
Kernel intervals are on the Nsight clock, correlated through service
threads and streams. Kernel union divided by that same Cargo interval
measures duty fraction. It cannot establish SM occupancy. Inspect
`mutations` for rejected clock and physical count controls.

## Native programs and CPU controls

New, separate clients use fresh rlibs from stock, disabled fork, matched
materialization via LLVM and GPU. No equivalent flat CPU worker exists.
The 16 generated HIR libraries and Adler GPU4 graph reuse whole-batch's
release and inlining settings. The lexer pair uses the frozen release
graph. In the Nix shell on Linux AArch64, Python and the measured client
both use CLOCK_MONOTONIC. Ten balanced randomized rounds follow a warmup.
`native/*/samples.jsonl` records nanoseconds from parent spawn through
entry, setup, repeated work, checksum and encoding, stdout write and
flush, then reporting and teardown. Execution comparisons use only the
loop. Setup includes runtime seed and repeat arguments. Verify every
model output before accumulation, and every accumulated output and
checksum against the independent inputs. Flip one output bit in a separate
GPU client run to require detection. Linked-symbol trap probes, disassembly,
symbol sizes, unwind frame data and static memory instruction counts are
outside the clock. Static counts use a crate-name substring, so they
exclude inlined caller code and can include a second sysroot copy of
`adler2::Adler32::write_slice`. Use the full mangled name and call target
in `native.asm` when attributing instructions to a specific implementation.
The quality field `passes` requires all
three paired GPU/control upper 95% bounds at or below 1.05. The narrower
preregistered prediction uses the GPU/stock median only.

Native trials use CPU 9. `developer/trials.jsonl` rechecks CPU-only clean
args-cli dev and generic public edit on cores 5–9 and 15–19 with eight
Cargo jobs, independent targets and the frozen edit protocol. These are
the higher-frequency cores of the measured GX10. A common affinity mask
limits scheduler variation but cannot exclude background load. Inspect
`setup.json` and `finished.json` for host state. Interpret these results
separately from unrestricted confirmation trials.
