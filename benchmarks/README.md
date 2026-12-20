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
