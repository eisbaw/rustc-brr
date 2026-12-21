# Cargo with rustc resident on CUDA

This candidate runs a real [rustc driver](../resident-rustc/README.md) on GX10 for **each compiled unit**. Each unit starts with a fresh process, a complete guest, argv, source files, target libraries and completed direct dependencies. The parser, resolution, query engine, type and borrow checking, monomorphization, MIR preparation, metadata and link request all run in one CUDA thread per crate. The parallel GPU7 backend emits the native AArch64 object on the same stream. A driver interpreting Rust compiler bytecode serially takes seconds to minutes per unit. See Hyp H-77b7a43f for the diagnostic costs.

## Reproduce

Use the [GX10 setup](../crate-batch/README.md#measurement) and [WASI prerequisites](../resident-rustc/README.md#reproduce-on-gx10). Run commands inside each project's Nix shell. After matching the fork and release checkout to the gitlink, run `just sync pin-inputs` locally. On GX10 run `just candidate worker batch flat whole-worker source-flat-worker` for the native comparison tools. Then run the following in the GX10 project root.

```sh
just resident-cargo
# Optional longer published dependency experiment
just resident-cargo args-cli

# Standalone build using the launcher produced above
python3 candidates/resident-cargo/build.py benchmarks runs/my-build tiny build
python3 candidates/resident-cargo/build.py benchmarks runs/my-build tiny check
```

The test recipe builds the WASI guest and both launchers first. Use `python3 candidates/resident-cargo/check.py tiny` or `graph` to repeat one suite on that build. The launcher hash file in `runs/resident-rustc` binds it to the built guest. Use a fresh artifact base per project and leave its private fingerprinted targets under the adapter's control. Each build prints the directory containing stdout, stderr, per-unit records, timings, hashes and the exact target in `run.json`. Cargo can replay earlier messages on a no-op. Only new physical records count.

## Ownership and checks

* [build.py](build.py) launches real release Cargo with two jobs and a frozen lockfile. A digest over the adapter, driver, worker embedding the guest, guest bytes, stage 1 linker driver and sysroot inputs selects the target. An exclusive lock guards the output digest ledger. The adapter verifies earlier products before reuse and adds this identity to genuine dep-info.
* [driver.py](driver.py) recognizes only source-free Cargo probes on the pinned control. For a build it checks the accepted argument forms, stages files at absolute paths in a per-unit virtual filesystem and runs the CUDA launcher. Paths in diagnostics and file!() can therefore be absolute. No host compiler is invoked on a Rust source path. The private transport in [run.cu](../resident-rustc/run.cu) validates the target and codegen options. The guest publishes dep-info and real metadata. A binary's check-only metadata is an empty file, matching rustc.
* For native builds the WASI driver uses `-Zno-link`. It serializes rustc's own CrateInfo, output filenames, encoded metadata and final module path into a private .rlink. A library exporting constants or generic definitions can have no native items. Only the guest's successful validation of an empty mono partition permits that marker. The GPU7 index stays inside the device. Ordinary Rust metadata may itself contain serialized MIR for downstream compilation.
* After all device kernels complete, the adapter receives diagnostics, counters, requested files and any final ELF. It checks a per-invocation nonce and product set, stages the object's final path, then invokes pristine stage 1 `-Zlink-only` on the .rlink. The host still performs archive packaging, metadata wrapping, native library selection and system linking. Artifact notices reach Cargo only after successful installation. Failed units return nonzero without substituting CPU source compilation. No device residency is claimed across Cargo invocations.
* [check.py](check.py) compares unchanged tiny with pinned CPU Cargo and a stock import of bench_input. A separate generated multi-module library and client exercise independent imports, archive object equality, two symbol traps, no-op, check-only, private and public edits, an invalid client, repair and a generic-only library. Nsight checks the per-process copy boundary. strace checks compiler and launcher execution on an edit. Negative checks include stale metadata, a substituted CPU launcher, unsupported flags and a stale receipt. Independent stock compiles run outside the experimental Cargo command.

## Limits

Trusted local research inputs only. Coverage is confined to the specific graphs tested above. Code using compile-time environment access such as `option_env!("CARGO_PKG_NAME")` can observe different results because the guest environment contains only `RUSTC_ICE=0`. These programs are outside the experiment. The driver accepts the frozen release settings and linked or check-only Rust lib, rlib and bin invocations, with the [guest and GPU7 capacity limits](../resident-rustc/README.md#checks-and-boundaries). Only .rs files under the source root's directory, direct Rust externs and pinned target libraries are staged. There is no general build-script environment, dynamic procedural macro loading, arbitrary include paths, incremental query reuse or LLVM backend. Cargo still controls dependency order and file freshness. A prebuilt Rust standard library, Cargo, probes and link-only work remain on the host. A launch per compiled crate repeats the guest and filesystem upload. Two jobs do not establish simultaneous device execution. Replacing interpreter dispatch and serial query evaluation is the main open performance problem. These diagnostics exclude the paired suite and runtime quality gates for a 2× claim.
