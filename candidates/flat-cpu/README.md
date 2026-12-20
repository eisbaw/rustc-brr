# flat-cpu

The [worker](worker.cpp) shares the resident compiler's specialization, scalar
transforms, liveness equations, register allocation and AArch64 ELF writer.
OpenMP assigns whole functions to a bounded team. Each CPU thread scans liveness
backwards until stable, so it can use new successor facts immediately. The GPU
updates all instructions in parallel. The two schedules must emit identical bytes.

Use the [matched release compiler and persistent GPU setup](../crate-batch/README.md).
After syncing the tree and running `just pin-inputs` locally, run in the GX10 Nix shell:

```sh
just worker
just batch
just flat-test
```

`just flat` builds the CPU worker and CUDA event probe. For a single invocation,
set `RUSTC_GPU_BACKEND` to the absolute path of `runs/flat-worker` and
`FLAT_THREADS` to 1–16 (default 1). The [comparison](compare.py) retains
artifacts in a new `runs/flat-*` directory. Its two inputs are the three-definition
pilot and a 16-definition binary tree. Both export one function. Use the scale sweep below for
multiple exports.

- Compile time includes process creation, rustc frontend, conversion, worker
  invocation, transport and object output. Each CPU worker starts fresh.
  The GPU client starts fresh and uses a prestarted one-slot service with
  no intentional queue delay. Service startup is recorded separately.
  The pristine LLVM compiler runs under the same object flags. The six modes
  each have one warmup, then 12 shuffled, balanced trials. The 95% intervals
  bootstrap paired CPU/GPU ratios. Native driver compilation and link time
  is a separate single observation per implementation.
- Execution time replays the same captured MIR 32 times per mode, dropping the
  first sample. The CPU steady clock includes team scheduling. CUDA events
  bracket the four kernels, including intervening gaps. Both clocks exclude
  input validation, transfers, startup and output verification.
  Every replay checks byte parity. These short probes do not model Cargo builds.

See [GX10 evidence](../../hyp/evidence/E-997e050a-3f20-4b05-9a4c-00c6acdd5d78.md)
for the measured results. Keep upstream LLVM as the stronger object-build
baseline on these fixtures.

## Independent exports

After preparing the matched release compiler and syncing and pinning the
sources, run `just scale` on GX10. The [sweep](scale.py) rebuilds the workers
and compares 1, 16, 256 and 4,096 exports sharing one generic helper.
Each export uses the same fixed body. For every object, check the exact
global function set and link a precompiled C driver. Run all exports on
six input pairs including wraparound. After each sweep point, change the
middle export and require only its three affected calls to fail verification.

The seven modes are four flat CPU thread counts, pristine LLVM and two GPU
modes. Cold includes a new CUDA process and context per rustc invocation.
Warm uses a prestarted single-slot service. Both use warm system caches.
After one warmup, each mode occupies each position twice in 14 shuffled
cyclic and reversed trials. The object comparison uses identical flags
with optimization disabled. Keep replay timings separate.

- `pack_ms` runs inside the fork from the start of MIR extraction through
  object publication, including transport and worker startup. LLVM has
  no matching fork interval.
- `compile_ms` measures wall time from spawning rustc through exit.
  `linked_ms` adds a separate invocation of the native linker via `cc`.
  It excludes preparation of the common driver and native verification.
- Each metric selects the fastest median of 1, 2, 4 and 8 CPU threads for
  that point. The 95% bootstrap intervals on paired ratios are conditional
  on this selection. Ratios above one favor the GPU. Files under
  `runs/scale-*` include source hashes, binaries, stderr, per-trial samples,
  service log and summaries.
