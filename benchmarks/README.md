# GX10 corpus v1

The five equally weighted packages in [cases.json](cases.json) are the frozen suite. Each row specifies the complete argument list and expected decimal output, with one trailing newline, empty stderr and exit 0. No stdin or input files are needed.

| Package | Code compiled |
| --- | --- |
| tiny | Arithmetic control and shared input library |
| args-cli | pico-args option parsing and positional argument handling |
| generic | itertools generic tuple combinations, filtering, deduplication and sorting |
| compiler | Published rustc_lexer source and a Rust identifier scan |
| derive-json | Serde procedural macro expansion, serialization and deserialization |

These are compact workloads using actual crates. The compiler case exercises a lexer, not a full rustc bootstrap. Results describe this corpus only. Record broader workloads in a separately versioned suite.

## Verify before timing

Use the repository Nix shell. Set `RUSTC` to an absolute compiler path or use the shell compiler for a setup check. Run `just prepare` once with network access on each host to populate Cargo's cache. Then run `just corpus` offline. It performs two independent clean dev builds per package, verifies both no-op builds, applies each edit separately, and compares edited results to clean builds of the edited source. These checks are untimed.

[Cargo.lock](Cargo.lock) pins registry versions and crate checksums. The [suite fingerprint](../tools/corpus.sha256) covers all files under this directory except README.md, including the lockfile, manifests, sources and cases. Keep output directories elsewhere. Record the parent Git revision and fingerprint per run. Any input change requires a new corpus revision and fresh controls. The fingerprint is computed by `tools.corpus.digest()`.

## Frozen timing protocol

On Linux AArch64 GX10 follow the [PRD](../PRD.md#gx10-measurement-protocol). Use eight Cargo jobs, native host defaults, empty Rust flags, no compiler cache wrappers, and default features plus those in the manifests. Use the same Cargo, linker, bootstrap configuration, target and compiler settings on each side. The [workspace profiles](Cargo.toml) set optimization, codegen units, LTO and incremental reuse. Use a fresh workspace copy and isolated target per observation. Never reuse build products across packages or compilers.

The command in [tools/corpus.py](../tools/corpus.py) is `cargo build --frozen --jobs 8 --profile PROFILE --package NAME --message-format=json-render-diagnostics`. Start the monotonic timer immediately before invoking Cargo, stop after exit, and retain the output and status. Include build scripts, compilation, GPU startup, synchronization and linking. Exclude preparation, copying, priming, patching, parsing the output, program execution and profiling. Measure the latter two separately. Keep the OS page cache warm, Cargo dependencies fetched, and compiler workers cold. Label persistent-worker trials separately.

| Scenario | Starting state | Timed build |
| --- | --- | --- |
| release | Empty target | release, primary metric |
| dev | Empty target | dev |
| noop | Primed dev | dev, unchanged, no rebuilt artifacts |
| leaf | Independently primed dev | dev, add 7 in the binary, only the binary should rebuild |
| public | Independently primed dev | dev, change the public input constant from u32 1 to u16 10, rebuild library and binary, output increases by 9 |

Use `edit()` for the two patches. Inspect Cargo's fresh flags on every trial. Require expected output and edited clean equivalence. Retain all failures and record reasons before reruns. Never drop a workload or substitute a CPU fallback for a GPU success. After one untimed warmup, use ten CPU observations per case for baseline characterization. For comparisons use ten randomized pairs per case, five of each order, shuffling with Python Random seed 520023 and iterating packages and scenarios in the table order above. Report all paired ratios, workload medians, equal-weight geometric mean for release and bootstrap intervals per PRD.

## Capture a CPU baseline on GX10

Follow the [control setup](../docs/gpu-experiments.md#performance-control), including the pinned measureme tools in `runs/measureme`.
Build `library` in full. Building only `library/std` omits the `proc_macro` dependency of derive-json.
Keep the timing and diagnostic runs sequential, using fresh directory names for each attempt.

```sh
just baseline runs/cpu
just trace runs/trace
just report runs/cpu runs/trace > runs/result.json
```

The runner checks each release artifact before starting the matrix. Each case then starts with an excluded warmup at iteration zero. Cargo outputs and errors, timings, fingerprints and host state stay in the run directory. The report writes `compact.csv` there and prints JSON. Times are milliseconds. CPU time adds user and system time of Cargo and its children. Linux wait4 peak RSS in KiB is the largest individual process peak, not a simultaneous sum. The spread covers the minimum to maximum of the ten measured wall times.

## Interpret the release model

Each package has two additional release builds. The first uses Cargo timings and the default rustc self-profile, decoded by crox. The second enables LLVM pass events for inspection and retains the per-process summarize JSON. Both include tracing overhead. Do not mix their durations with latency samples.

The model subtracts the union of selected events within each rustc invocation. This includes optimized MIR queries, mono collection, lowering, LLVM optimization and object emission. Some of these events include CPU work such as type queries. Missing events and gaps stay in place. The wall breakdown assigns concurrent events once in the priority order in [report.py](../tools/report.py). The time attributed to running build scripts comes from the Cargo timing report. Link and script intervals take priority over simultaneous backend work. Unclassified time is explicit.

The replay keeps Cargo's observed release edges, including early metadata, and the order of every non-overlapping pair of units. It subtracts eligible work before each release and recomputes when the last prerequisite finishes, retaining observed idle gaps. Remaining job overlap is constrained by this observed order. The per-process start is matched by crate name and closest timestamp, including identical build-script names. Cargo rounds units to centiseconds. CPU contention, profiling overhead, coarse timestamps and alternate schedules can move the result. The estimate describes one instrumented schedule, not a guaranteed speedup or a bound on all possible compilers.

Compare replay savings against `exclusive_us` (eligible activity in all active compiler processes with no classified frontend, MIR checking, script or link overlap) and `eligible_union_us` (any selected event on any thread). These are sensitivity checks, not confidence intervals. Small events below one microsecond are omitted by the trace decoder. Keep conclusions tentative near a threshold.

## Profile frontend work and capture MIR graphs

After syncing the candidate sources and running `just pin-inputs` locally, use new directories on GX10 inside the Nix shell.

```sh
just inventory runs/inventory-control
just inventory runs/inventory-fork --role candidate --rustflags=-Zthreads=4 --no-graphs
```

The default uses the pristine compiler. The candidate role checks the matched release fork before invoking it. Both reject GPU worker switches. User flags apply to both builds. The first build records Cargo and rustc timings and checks the linked profiles against Cargo artifacts. The target probe and the proc_macro2 build script's metadata probe are listed separately. The optional second build dumps MIR graphs. Both builds execute and check the resulting binary. Use these instrumented runs only for diagnosis.

`inventory.json` reports per-package wall partitions, observed peak simultaneous Cargo compilation units, hashes and schedule replays. The early stages include frontend queries, MIR construction, borrow checking, drop elaboration and const checks, and residual MIR checks. The combined replay subtracts their union with the backend intervals. Even instant queries may leave substantial link and unclassified time. A peak unit count says little about sustained overlap.

Each line of `<package>/mir/graphs.jsonl` identifies a body by package, crate name plus Cargo metadata, and the compiler's dump filename stem. Keys apply to one pinned build configuration. The SHA-256 in `cfg.graphs_sha256` covers the raw JSONL bytes. The array `successors[i]` holds the target block indices for block i, including repeated targets and unwind edges to cleanup blocks. `cleanup` lists those blocks and `unreachable` lists blocks disconnected from entry block 0. Terminal actions without a block destination add no edge. Inspect the paired MIR and Graphviz files under `mir/units` for terminator kinds.

Counts describe bodies dumped at `runtime-post-cleanup`. They include compiled dependencies and build scripts, with zero-body units listed explicitly. Definitions that never reach this pass, including compile-time-only values, are outside this inventory. The parser verifies paired files and contiguous block IDs. It cannot detect a body if rustc emits neither file. Generic definitions can yield many machine-code instances, and repeated dependencies across packages are counted per build.
