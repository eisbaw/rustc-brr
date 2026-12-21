# GPU7 scheduling on live Cargo requests

TASK-071 tests [H-943d6531](../../hyp/hypotheses/H-943d6531-0af1-444f-b505-ea52a6d106ae.md).
Use the [matched release setup](../source-confirmation/README.md) and run
the following in the project Nix shells, with the candidate files staged.

```sh
# Source host
just sync pin-inputs
# GX10, under ~/topics/rust_gpu_accel
just worker batch flat stage-service
# To repeat on unchanged verified binaries
python3 candidates/stage-service/run.py
```

Each run leaves a new `runs/stage-service-*` directory. Inspect
`identity.json`, `policy.json`, `references.json` and `cargo.jsonl`. A failed
run leaves the failing Cargo logs, worker stderr and `failure.log`.
This warm service screen uses the existing experimental compiler fork,
eight pinned CPUs and eight Cargo jobs. Each mode gets an excluded warmup,
three shuffled clean release builds per graph, then a separate trace.
The comparison covers a small subset and cannot establish a suite gain.

## Boundary and controls

* The independent graph has eight generated libraries with 512 functions
  each. Host rustc builds the driver, which exercises every linked function
  and checks its output against independent Python calculations.
* In the dependency graph host rustc builds bench_input and either.
  The two GPU7 units are itertools and generic. The existing generic
  checker verifies the final linked instructions and relocation targets.
* Both graphs use CPU parsing, analysis, MIR preparation, ABI, metadata,
  packaging and native linking. Only supported GPU7 requests enter the
  service. The same client carries mask 31 for every policy. CUDA performs
  simplification, SSA passes, lowering, allocation, layout and ELF emission.
  Per-request nonces, request and ELF receipts, archive member hashes and
  execution are checked against fresh one-shot references outside timing.
* Serial holds the shared worker gate from validation through output
  hashing. Streams dispatches immediately on private nonblocking streams.
  Padded, compact and work group only fully prepared requests. Validation,
  copying and hashing finish before admission. The first ready request
  sets a 200 µs deadline. Any participant can issue the grid at expiry.
  No future unit, graph size or metadata release is a launch condition.
  The deadline bounds admission. Host scheduling and device execution
  can take longer.
* Each group uses one issuer and a shared stage grid in one CUDA context.
  Independent groups can overlap. Padded uses item × unit coordinates.
  Compact interleaves valid keys. Work stably orders compact keys by
  descending input MIR operation count, a proxy for remaining lowering
  cost. No device census or mid-pipeline regrouping is performed.
  All modes reserve eight 16 MiB slots and publish complete objects via
  mapped pages. Stream completion fences a group's publication.

## Reading the clocks

Use integer labels for the timing population. `wall_ns` spans Cargo launch
through exit, including host and linker work. `first_us` and `last_us`
run from first client send to observed device publication. `finish_us`
ends at the final socket send. `units_per_s` uses that latter interval.
For Cargo throughput divide the row count by Cargo wall seconds.

Each request records host monotonic microseconds. `queue_us` counts
connection and serial gate delay. `prepare_us` measures validation,
staging and hashing. `hold_us` covers ready-to-issue delay including
host scheduling after the deadline. `latency_us` covers send through reply,
and `after_first_us` is publication lag from the first publication.
`batch` identifies the grid. Count `key_us` once per grid for host key
construction, including sorting. Key transfers are included in wall time.
`padded` counts hypothetical rectangular work versus `total` valid items.

The separate `trace` rows use CUDA global timer intervals from lowering
blocks. The sweep counts distinct active units, combining concurrent
blocks from the same unit. `lower` reports union and multi-unit overlap
in nanoseconds. This covers lowering only and does not measure occupancy.
The serial control must have zero overlap.

`bursts.jsonl` deliberately withholds the final word of one, two, four or
eight real requests, then releases all sockets. Compare actual `sizes`,
padding and `release_to_reply_us` separately from natural arrivals.
`isolation.json` checks two crossed response envelopes and one GPU fragment
overflow beside a healthy peer in the same compact grid. The failed slot
must publish no reply and the survivor must match every reference byte.
