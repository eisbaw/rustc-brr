# Generated executable throughput

On GX10, after preparing the pinned stage 1 toolchains, run

```sh
nix-shell shell.nix --run 'just source-throughput'
```

For a single graph use `just source-throughput --sizes 8` inside the shell.
Each requested size creates a separate `runs/source-throughput-<size>-*/`.
The generated graphs have 8, 32 or 64 independent binaries, eight Cargo jobs
and no dependencies. Target `modelN` uses seed `520023 + N`, 1,023 model
functions, a Rust entry point and 512 loops driven by the argument count.
These generated programs exercise the restricted SRC6 compiler. Compilation
of rustc itself and Cargo metadata production are outside this screen.

Each randomized group pairs a cold and persistent build per mode. Both
use new Cargo targets. A single native worker stays alive for the pair.
Cold time starts at its launch, before CUDA initialization. Persistent and
stock time start at Cargo invocation. All stop at Cargo exit. The first
group warms the system and the next three supply the paired ratios.
Stock runs ordinary rustc. CPU4 and CPU8 run the indexed native compiler.
The serialized and live GPU modes share four packed device slots and
the same parallel source scan. Their scheduling differs at the worker lock.
The CPU performs scalar scans and uses a different scratch layout. Comparisons
against stock include changes to the compiler, code quality and startup.

* `design.json` fixes inputs, trial order and worker settings before timing.
  `inputs.json` records compiler and worker identities.
* `attempts/*/` contains Cargo output, live arrival timestamps, action
  logs and per-binary output checks. Validation runs after timing. It
  checks all five runtime inputs, the native call graph and ELF identity
  across services. Runtime samples include process startup and pool the five
  inputs across binaries. They cannot establish the suite runtime gate.
* `summary.json` reports milliseconds through Cargo exit and source bodies
  per second including the entry point. For each comparison row,
  `speedup_of_packed` divides its wall time by live GPU wall time.
  `speedup_vs_stock` divides stock time by that row's wall time.
  A positive `gap_10x_ms` is the amount over the stock time divided by ten.
  Child CPU times cover Cargo and its subprocesses. Service CPU and maximum
  resident memory are recorded for the pair. Device free memory readings
  are system-wide snapshots.
  First and last timestamps record when the pipe reader observed Cargo
  artifacts. If it lags process exit, `reader_lag_ms` reports the excess.
  `peak_waiting` counts simultaneous waits for acceptance or the service
  lock. These intervals exclude uploading the request.
* `trace-*.json` records separate Nsight runs. `overlap_us` measures wall
  time with kernels from at least two distinct requests running together,
  counting each interval once. The serialized control must have zero overlap.
  The live trace also checks rejection of an unregistered target and a pair
  of crossed response nonces.

The reported first cold win is the smallest tested graph where the median
paired ratio exceeds one. A trial over discrete graph sizes cannot locate an
exact crossover between those sizes.
