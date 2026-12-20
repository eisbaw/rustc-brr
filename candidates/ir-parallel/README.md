# Parallel interference inside a function

Set `GPU_IR_SCHEDULE=lanes` on a fresh worker or on the batch server
before it starts. An unset value or `serial` keeps the serial allocator.
Both choices compose with either [function schedule](../unit-parallel/README.md).
Use fresh targets. Cargo does not fingerprint these settings.

After liveness converges, one warp reads the live masks for the function.
Each lane builds the interference row for one local by OR-ing all masks
containing that local. Its own bit can be present. The greedy colorer only
checks lower-numbered locals. Concurrently each lane owns every 32nd
instruction for dead marking. Two votes per group of 32 count folded and
dead operations, including the final partial group. A warp barrier publishes
all rows and rewritten instructions before lane zero assigns colors and
emits native code. Calls retain their effects. The CPU reference uses a
reverse fixed-point scan followed by the serial instruction-major allocator.
Both paths retain the existing data-dependent transfer for unused expressions.

## Reproduce on GX10

Prepare the [release compilers](../crate-batch/README.md), sync sources
and run `just pin-inputs` locally. In the GX10 Nix shell run

```sh
just prepare
just worker batch flat
just ir-parallel
just differential --ir-schedule lanes
just differential --ir-schedule lanes --unit-schedule warp
```

Check `complete` in `runs/ir-parallel-*/results.json`. Each case stores the
GPU5 request, raw fact dumps and CUDA event logs. To inspect one request run

```sh
GPU_IR_SCHEDULE=lanes runs/flat-events --ir-facts < request > gpu.o
runs/flat-worker --ir-facts < request > cpu.o
cmp cpu.o gpu.o
```

The optional probe snapshots each specialized body before helper pruning.
On stderr each `facts` line gives instance index, definition, substitution,
parallel path flag, iterations, instruction and local counts, folds,
eliminations, color count, one live-mask/opcode pair per instruction and
one interference-mask/color pair per local. The harness verifies the actual
path, compares every instance with the CPU and rejects a deliberately
flipped live bit. Iteration counts differ between scan algorithms.
Timing runs omit this snapshot.

CUDA events cover the instance grid (including preparation, liveness,
allocation and selection) and the entire resident pipeline separately.
The CPU comparison times one-thread execution of the in-memory pipeline.
Each series discards one warmup, then records 31 samples. Occupancy is the
CUDA theoretical limit. Ballots and mask tests are derived from specialized
body dimensions. These are algorithmic counts, not hardware counters.
Ten balanced pairs compare serial and lane-based allocation with the block
schedule and two warm services, including 4,096 exports and the separate
[registry workload](../real-rust/README.md). Startup, object compilation
and native link time are separate. Cargo time includes linking. These
measurements screen the scheduling choices before full-suite evaluation.
