# GX10 research gates

The [PRD](PRD.md) owns the speed and quality targets. The
[frozen Cargo suite](benchmarks/README.md) is the denominator for the 2× goal.
Keep its sources, profiles and lockfile fixed. Additional published crates,
wide graphs and compiler stressors get separate results. Register each
candidate's prediction, input, comparator, unit of time and failure condition
in Hyp before collecting the observations used to judge it.

## What can support a speed claim

1. Use the same host, pinned control and verified release fork, job budget,
   optimization and linker. Record any intentional scheduling difference.
   Keep worker hashes, source identity, order, errors and raw measurements.
2. Measure Cargo launch through exit after native linking. Use empty targets,
   frozen offline inputs, one excluded warmup and at least ten randomized,
   balanced paired trials. Freeze the contender before confirmation. Use
   cold starts for the primary 2× gate. Report persistent workers separately including
   service startup. Profile in separate runs. Count simultaneous intervals
   once when attributing elapsed time.
3. Check expected output, Cargo freshness, symbols, CPU/GPU coverage and
   worker identity. Compare with the same fork with the experiment disabled.
   Keep flat CPU as an algorithm control. Show fallback, rejection and
   CPU-only units explicitly. A GPU analysis of a body and a GPU-emitted
   body are different claims. An IR replay cannot establish build speed.
4. Report every package's paired median and 95% bootstrap interval, plus
   an equal-weight release geometric mean resampling within each package.
   A lower bound below 2× misses the build target. Apply the PRD runtime
   quality gate (per-program runtime ratio upper 95% bound ≤1.05) and check
   clean dev, no-op, leaf and public edits before recommending a default. Never omit a
   failing package, serve cached objects as clean builds or count a drop
   in optimization level as a speedup. Account for total host concurrency
   across Cargo jobs, frontend pools and workers. Compare policies under a
   matched CPU budget and isolate scheduling changes from algorithm changes.

## Correctness and concurrency

Run local `just test` and `just e2e` in the Nix shell. The latter is a
native environment smoke test. Use GX10 for the compiler gates. Run
`just oracle --worker "$PWD/runs/worker"`, `just coverage`, `just cargo-gpu`
and `just differential` for changes to the common pipeline. For a new mode
exercise the changed path explicitly. Capture a deliberate wrong result,
missing dispatch or stale input and require the check to fail.

For schedules of the same transformations compare packed requests, live sets
or equivalent intermediate results, and output ELF bytes against a deterministic
reference. For differing transforms check ABI and execution against LLVM and
an independent result. Include joins, loops, spill pressure and uneven sizes.
Reorder independent submissions and check each response against the correct
crate, including failed neighbors. Report launch geometry and host concurrency
separately. Prove simultaneous device work using timestamped device activities
correlated to requests and a deliberately serialized control. Run CUDA memory, synchronization and race
checks on changed kernels after integration. Preserve the seed, failing input,
command, tool versions and traces for a mismatch before reducing it.

## Research records

Use one directory per design under `candidates/`. Log compact samples and
retrievable trace locations and checksums in Hyp. Record a negative or
inconclusive result when warranted. Track actionable issues through the
Backlog CLI. The next design should address a measured part of the end-to-end
critical path.
