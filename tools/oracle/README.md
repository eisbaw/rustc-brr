# Native object oracle

On GX10, enter the project Nix shell with the stage 1 control and fork built.

```sh
just oracle
just oracle --mutate
just oracle --worker /absolute/path/to/worker
```

The first command compares the two CPU compilers. Both must export `gpu_entry` and preserve the two call edges in [kernel.rs](kernel.rs). A second variant replaces the increment 3 with 7 to detect a worker returning a fixed object. A Rust FFI caller links each object separately. Each execution must exit successfully with empty stderr and the expected value calculated independently in Python. The input set covers zero, both sides of the branch, signed and unsigned boundaries, and 32 seeded pairs.

The second command is a negative test. It should exit 1 on input `0 1` with expected 3 and observed 4. A nonzero exit from setup alone does not demonstrate detection.

The third command sets `RUSTC_GPU_BACKEND` only for the fork object build. The harness requires the emitted bytes to match the worker's stdout. The fork must reject aggregates, memory, drops and unwind mode with exit 1, no object and a diagnostic containing both `GPU` and `unsupported`. The control builds and executes all four inputs to demonstrate they are valid Rust. Device execution still needs an independent trace.

Each invocation creates a new directory under `runs/oracle/`. Keep its source copies, seed, compiler identities, objects, disassembly, diagnostics and `commands.sh` together. For a runtime mismatch, run `bash reproduce.sh` there to replay just the failing input against the retained executable. A failed check blocks performance comparisons. The CPU check alone never qualifies a GPU run.
