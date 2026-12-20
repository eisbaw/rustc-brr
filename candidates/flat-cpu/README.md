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
pilot and a 16-definition binary tree. Both export one function. TASK-014
tracks the larger multi-export experiment.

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
  bracket the three kernels, including intervening gaps. Both clocks exclude
  input validation, arena resets, transfers, startup and output verification.
  Every replay checks byte parity. These short probes do not model Cargo builds.

See [GX10 evidence](../../hyp/evidence/E-997e050a-3f20-4b05-9a4c-00c6acdd5d78.md)
for the measured results. Keep upstream LLVM as the stronger object-build
baseline on these fixtures.
