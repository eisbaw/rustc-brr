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

The first command supplies tools. `just setup` initializes the shallow Rust submodule at the Git pin. For a fresh clone create a local branch inside it before editing, for example `git -C candidates/resident-mir/rust switch -c gpu/resident-mir`. The current workspace already has that branch. Keep fork commits available to both machines before advancing the parent gitlink. The submodule URL points to upstream until we publish a separate fork.

`just e2e` compiles, links and runs a small native program with the shell compiler or an explicit `RUSTC`. It checks the environment only. `just check` and `just build` invoke Rust bootstrap directly. Stage 1 artifacts stay under `candidates/resident-mir/rust/build/`. Keep that cache between edits. Allow space for the toolchain and downloads on the first build.

## GX10

The prepared workspace is `gx10:~/topics/rust_gpu_accel`. Run from the local Nix shell.

```sh
just sync
ssh gx10 'cd topics/rust_gpu_accel && nix-shell --run "just e2e"'
```

Sync is one-way. Both Rust checkouts must already have the same HEAD. It copies tracked working files, including unstaged edits. Stage new files first. It preserves remote Git state, caches and results. It does not remove obsolete files or transfer commits. Keep source edits local and check the remote diff against the intended source before profiling. Use a fresh checkout for a clean performance control.

## Research workflow

```sh
backlog task list --plain
backlog task view TASK-001 --plain
hyp status
hyp check
```

Use the Backlog CLI for actionable tasks and dependencies. Use Hyp for tentative explanations, falsification criteria, observations and raw evidence. Link records in both directions as work proceeds. Run these tools locally. The first experiment is the GX10 baseline in TASK-001 through TASK-003.
