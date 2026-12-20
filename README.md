# Rust GPU acceleration

[Research aim](RESEARCH.md) · [PRD and experiment protocol](PRD.md) · [Candidate designs](candidates)

The first research question is how much of a Rust build on GX10 we can accelerate by replacing runtime MIR optimization through native object emission in one GPU implementation.

## Start here

```sh
nix-shell
just setup
just e2e
just check
just build
```

Clone the parent without recursion. Inside the Nix shell, `just setup` fetches the shallow Rust base and restores our exact compiler revision from [rust.bundle](candidates/resident-mir/rust.bundle). Upstream has only the base. Before editing a fresh checkout, create a local branch with `git -C candidates/resident-mir/rust switch -c gpu/resident-mir`. For each fork revision refresh the bundle with `git -C candidates/resident-mir/rust bundle create ../rust.bundle refs/heads/gpu/resident-mir ^520023de9bc5a90231e54237a7d453f9ed5f9a13` and stage the bundle and gitlink together.

`just e2e` compiles, links and runs a small native program with the shell compiler or an explicit `RUSTC`. It checks the environment only. Run `just test` locally for the timing and replay regression tests. The compiler fixture requires a Git clone of this parent repository. The rsynced GX10 directory lacks that Git history.

`just check` and `just build` invoke Rust bootstrap directly. Stage 1 artifacts stay under `candidates/resident-mir/rust/build/`. Keep that cache between edits. Allow space for the toolchain and downloads on the first build.

## GX10

The prepared workspace is `gx10:~/topics/rust_gpu_accel`. Run from the local Nix shell.

```sh
just sync
just pin-inputs
ssh gx10 'cd topics/rust_gpu_accel && nix-shell --run "just e2e"'
```

Sync is one-way. Both Rust checkouts must already have the same HEAD. It copies tracked working files, including unstaged edits. Stage new files first. It preserves remote Git state, caches and results. It does not remove obsolete files or transfer commits. Keep source edits local and check the remote diff against the intended source before profiling. Use a fresh checkout for a clean performance control.

## Performance control

After syncing and pinning, run the following in the GX10 workspace inside its Nix shell.

```sh
just prepare
just control
just preflight > runs/control/preflight.json
just candidate
```

`just control` bootstraps unmodified stage 1 in `runs/control/rust` with release optimizations, debug assertions off and incremental compilation disabled. The exact upstream pin and settings are in [control.py](tools/control.py). Rebuilding reuses its separate Cargo cache. The development compiler retains its incremental configuration.

`just candidate` uses that same command in a separate clean checkout and records the verified compiler in `runs/candidate/build.json`. See [updating the performance checkout](candidates/crate-batch/README.md#measurement) after a fork commit. Every candidate timing harness uses `batch.manifest()` to verify this record alongside the control. Earlier measurements such as [the first GPU3 comparison](hyp/evidence/E-17a21e3b-7bfb-44dc-97d7-0c5242ebba46.md) recorded the fork revision and compiler digest without enforcing the complete candidate sysroot and bootstrap record.

After `just worker` and `just batch`, run `just linked` on GX10. Use `just linked --runtime-cpu 9` to pin native benchmark execution to one permitted CPU with `taskset`. Compilation and linking inherit the original CPU mask. The default keeps that mask for all processes. The manifest records both the inherited mask and the runtime selection. Report fixed-core results separately from unpinned runs.

`just pin-inputs` computes the intended fork, corpus and tool identities locally. Repeat after changing inputs. On GX10, preflight fails on a mismatched working tree, changed sysroot, dirty control or changed submodule. Initialized submodules must match their Git pins. The fork fingerprint covers working files outside Git metadata, bootstrap build output and Python caches. Preserve the preflight JSON with each experiment and reference its fingerprints from every observation. Call `control.preflight()` before timing from a script under `tools/` and set Cargo's `RUSTC` to the returned `rustc` path.

To check the profiler on a fresh output directory, compile `tools/smoke.rs` with `runs/control/rust/build/host/stage1/bin/rustc --edition=2021 -O -Zself-profile=DIR -o DIR/native`. Running `DIR/native 100` must print `5050`. Decode the profile with `summarize summarize --json DIR/*.mm_profdata` from [measureme](https://github.com/rust-lang/measureme/tree/d3d4cac8b18d53b55e6d5425371a4422c9d83c86) built using `cargo build --release -p summarize -p crox`.

## Cargo prototype

The [native Cargo example](candidates/resident-mir/README.md#native-cargo-dependencies) builds the frozen compiler workload with a GPU-generated Rust function in its lexer dependency. Run `just cargo-gpu` on GX10 to verify linker inputs, edited rebuilds and CPU coverage. Most Rust code in the suite still compiles on CPU.

## Research workflow

```sh
backlog task list --plain
backlog task view TASK-001 --plain
hyp status
hyp check
```

Use the Backlog CLI for actionable tasks and dependencies. Use Hyp for tentative explanations, falsification criteria, observations and raw evidence. Link records in both directions as work proceeds. Run these tools locally. The first experiment is the GX10 baseline in TASK-001 through TASK-003.
