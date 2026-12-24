# Original lexer MIR and the compiler benchmark

The frozen Cargo package named `compiler` counts identifiers with
`rustc_lexer`. Prepare the [paired stage 1 toolchains](../../docs/gpu-experiments.md)
and offline registry on GX10. For one fresh target, then the full experiment, run

```sh
nix-shell shell.nix --run 'just original-program --smoke --device gpu --policy resolved'
nix-shell shell.nix --run 'just original-program'
```

Smoke defaults to the indexed CPU schedule. It verifies one Cargo build and
its output. The full experiment uses the [combined service](../compiler-program/)
with a different library schedule. CUDA traces and negative controls run
separately from timed builds. Each invocation prints its fresh directory
under `runs/`. A failed run leaves per-attempt diagnostics there.

The GPU path uploads the lexer's resolved or typed representation. CUDA
produces an ELF object and an LRM1 packet of original runtime MIR. The host
checks the packet, encodes metadata and publishes the archive. CPU rustc
then prepares monomorphized MIR for the consumer. Its GPU7 backend emits
the native object in the same service and CUDA context. CPU tools link the
executable. The lexer and consumer have a dependency and run in order.
`unicode_xid` and `bench_input` still use stock CPU compilation.

The native consumer exercises the iterator chain, importing `gpu_rust_62`
for `first_token`. The two generic callback clients in `clients/` use
stock rustc on the published archives. For kernel and transfer evidence see
`trace-*/gpu/timeline.json`. The independent consumer inventories, link and
unwind audits are in `proof/*/native/manifest/manifest.json`. Compare paired
total build times and runtime ratios in `results.json`. A cold trial
starts at service launch and includes time between readiness and the Cargo
build. Persistent trials reuse the compiler processes with a fresh Cargo
target each time. Both exclude one-time toolchain and dependency preparation,
the external declaration inventory and shutdown. Separate `clock-*` builds
record Cargo artifact arrivals (observation times), the request interval and
rustc's `run_linker` duration in `timing.json`. These instrumented builds
are excluded from the wall clock comparisons.
