# Function scheduling within a crate

Set `GPU_UNIT_SCHEDULE=warp` on the fresh CUDA worker or on the batch
server when it starts. An unset value or `block` selects the original
256-thread block per function. Unknown schedules fail before dispatch.
Use fresh Cargo targets when changing the schedule. Cargo does not fingerprint
the worker's schedule variable and a running daemon retains its startup mode.

Each warp owns one specialized function of at most 64 instructions. Two
warps share a block and each has a compact body, liveness storage and
optimizer. Each lane handles two program counters. All 32 lanes read both
old successor sets before publishing either new live set. Whole warps skip
absent or heavy instances. When a batch's capacity exceeds 64 instructions,
a complementary grid handles only heavy functions with the original kernel.
This retains instance IDs, scratch offsets and ELF order, at the cost of
launching idle teams on skewed inputs. Coloring and emission still run on
one lane per function.

## Reproduce on GX10

Prepare the [release compilers](../crate-batch/README.md), sync the source
and run `just pin-inputs` locally. In the GX10 Nix shell run

```sh
just prepare
just worker batch flat
just differential --unit-schedule warp
just unit-parallel
```

Check `complete` in `runs/unit-parallel-*/results.json`. The two synthetic
GPU5 orders exercise odd tail counts, 31/32/33/63/64/65 and maximum-length
functions with branches. Flat CPU, default block and warp outputs must
match byte for byte and pass native execution. Unequal batches include
real predicate requests. The differential run checks generated Rust,
loops, spills, optimizer fallback and an intentionally wrong result.

The CUDA event probe `runs/flat-events --replay` times the resident pipeline
on an existing request. `--unit-profile` times just the instance grids,
including the heavy grid when applicable. It records op counts before
pruning and CUDA's occupancy limit per SM, shared storage per block and
register count per thread. Occupancy is theoretical. Both modes exclude
setup and transfers and discard one warmup from 32 repetitions.

Ten balanced pairs compare persistent servers on 4,096 Rust exports and
the separate [registry graph](../real-rust/README.md). Each pair records
rustc object time and native link time separately, plus a clean Cargo build
including linking. Both servers reside simultaneously, receiving requests
one at a time. Startup is separate. This screens schedules only. It cannot
establish a cold Cargo speedup across the frozen corpus.
