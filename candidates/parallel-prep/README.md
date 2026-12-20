# Parallel frontend and MIR preparation

This candidate runs on the CPU inside the [fork](../resident-mir/rust).
Rustc keeps its own thread pool and Cargo jobserver. The new schedules are
opt-in. After [preparing the pinned release compiler](../crate-batch/README.md),
sync and pin the tree locally. On GX10 inside the project Nix shell run

```sh
just prepare
just worker batch flat
just parallel-prep
```

The harness opens a new directory under `runs/parallel-prep-*`. It verifies
both compiler identities, worker and service, then writes a manifest,
diagnostics, raw build logs and results. Require `complete: true` in the
results. A wall clock starts immediately before Cargo or rustc and ends
after exit. Linking and execution of the synthetic C caller are separate
checks. The registry trials include capture instrumentation.

## Controls

Use a fresh Cargo target per configuration. Cargo does not fingerprint
these scheduling switches. They should leave emitted behavior unchanged.

| Environment variable | Selection |
| --- | --- |
| `RUSTC_GPU_FRONTEND` | Unset preserves rustc defaults. Choose 1, sync (one thread with locks), 2, 4, 8 or adaptive. Explicit rustc job flags conflict with this setting. |
| `RUSTC_GPU_LARGE_CRATES` | Comma-separated crate identifiers required by adaptive. Listed crates request four frontend jobs and others one. [prep.py](prep.py) selects dependencies above 500 bodies in the control inventory and regex_syntax. |
| `RUSTC_GPU_RANK` | Set to enable a stable descending HIR node count queue for type checking and MIR checking at 256 body owners and two or more workers. Workers claim the next item atomically. |
| `RUSTC_GPU_PACK` | Unset uses direct serial emission into the request. Auto (`auto`) packs up to 256 bodies at once into separate vectors. Grouped (`grouped`) packs groups of 32 into a single vector per group in windows of 512 bodies. Both skip parallel packing below 128 bodies or with one worker. Use `force` to exercise per-body packing on small inputs. |
| `RUSTC_GPU_PREP_TRACE` | Set for pass traces. The value `span` skips per-body measurements for packing only. Other values also measure packing callbacks. |

Each temporary vector starts with local definition headers. The ordered
merge adjusts the four absolute word offsets, preserves relative instruction
indices and returns the first unsupported definition in plan order. A group
with an error returns the size of its valid prefix so earlier 16 MiB limit
violations still win. The per-body checks cap symbols, locals, blocks and
instructions. At most 512 bodies can occupy temporary vectors per parallel
window. The trace reports the largest process RSS separately from device
memory. The two are independent of total simultaneous host use.

## Measurement scope

* Check the serial and forced worker requests byte-for-byte, both mixed
  archives and native outputs with [real regex and lexer dependencies](../real-rust).
  The auto variant also checks no-op and edited rebuilds against clean.
* Exercise two simultaneous type errors and compare complete JSON records
  including spans against pristine rustc. Stock parallel rustc may emit those
  errors in either order. The single type error and first rejected pack error
  must match in order across runs. Keep raw diagnostic streams.
* Sweep 4,096 exports plus one generic helper, requiring the same packed
  bytes and ELF at one, four and eight frontend threads. Use the same
  persistent CUDA worker at four threads for all three measured schedules.
  Run an excluded warmup and five random order / reverse-order blocks per
  measurement mode. Separate uninstrumented compile walls, span-only pack
  times and fully instrumented measurements.
* Screen clean generic and derive-json builds offline with eight Cargo jobs
  and no GPU dispatch. Compare the stock compiler, unselected fork, fixed
  eight, adaptive, and adaptive with ranking. One excluded warmup and two
  balanced order blocks give four observations per mode. This is exploratory.
  Collect separate profiles for each fixed count, sync and adaptive modes.
  Leave the [full release gate](../../TESTING.md) to the integrated run.
* Each `GPU_PREP` line carries crate, phase, body count, frontend limit,
  whether ranking or parallel packing ran, span ns, setup ns, callback ns,
  peak in-flight callbacks and packed bytes. Setup includes sorting or planning.
  Callback time includes waits and nested queries. Peak callbacks measure
  concurrency, not simultaneous CPU execution. With pack callback timing
  disabled, the last two callback counters are zero. Pack ends before wire
  serialization. Cargo jobserver warnings invalidate measurements.
