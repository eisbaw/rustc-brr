# Stock Cargo clients and resident dependencies

Run `nix-shell --run 'just stock-graph'` on GX10 after preparing the
[paired release compilers](../crate-batch/README.md#measurement),
[frozen Cargo registry](../../benchmarks/README.md) and Nsight Systems.
Stage the changes and run `just sync pin-inputs` in the local Nix shell
before rebuilding the modified workers. The recipe rebuilds both workers.
It prints a new directory under `runs/`. Only a completed screen writes
`results.json`.

## Compilation boundary

The [wrapper](wrapper.sh) routes the selected unicode-xid and rustc_lexer
libraries to the pinned release fork with an explicit stock sysroot.
Cargo, bench_input and the consuming executable use pristine Rust.
The launcher sets both selected names before invoking Cargo so its
environment dependency checks see exactly what the driver recorded.
The [library experiment](../stock-whole/README.md) describes the ABI,
instance policy and pass boundary. Host rustc performs frontend analysis,
optimized MIR production, layout, metadata encoding, archiving, downstream
generic specialization and linking. GPU6 specializes indexed templates.
GPU7 takes concrete lexer MIR. Both produce the native object.

The CPU service uses [the same pass headers](../source-flat-cpu/README.md),
including GPU6 discovery and specialization. It executes each block with
one logical lane and parallelizes across independent requests. The two
selected libraries are dependent. Two available slots do not imply two
simultaneously executing compilations.

## Screen

The [harness](run.py) builds the unmodified four-unit compiler package
with frozen Cargo, eight jobs, release settings and empty rustflags.
It uses one workspace copy and fresh target directories. Round zero is
excluded. Three shuffled rounds measure the following modes.

| Mode | Work charged to total_ns |
|---|---|
| stock | Pristine Cargo launch through native link |
| disabled | Same using the fork throughout with GPU selection disabled |
| llvm | Pinned wrapper and matched materialization policy using LLVM |
| direct | Two one-shot CUDA workers including process setup and exit |
| cold | One new shared CUDA service from launch through shutdown |
| live | Cargo with a running two-slot CUDA service |
| serial | Cargo with a running service serializing compilation |
| cpu | Cargo with a running two-slot CPU service |

Cold service startup can overlap Cargo. Its measured interval includes
the launcher's identity checks after process creation and shutdown.
Persistent services remain alive between builds. Startup and shutdown
are logged separately. CUDA process creation is cold in the direct and
cold runs, while OS caches and other persistent contexts may be warm.
Compare live with cpu to isolate schedule and hardware effects, then
with stock to judge actual build latency. Compare serial with live
to test queue parallelism. The separate Nsight run binds uploads, CUDA
kernels, streams and process identity to physical requests. Runtime
measurements include process launch on 2,048 space-separated copies of
the frozen source snippet. Each binary runs six times with one warmup.
These are screening measurements on one package.

## Delivery and edits

A separate recorded direct build checks request identities, exact
CPU and GPU replies, actual archive members and execution of all three
native witnesses. Every timed native build must match those requests
and objects. Matched CPU and CUDA schedules must link identical binaries.
A mismatched reply fails the driver. A working partial build fails
the independent delivery audit.

The edit probes each prime a new target and keep a live service.
The first changes bench-input BIAS and checks the value delta and
zero additional requests. The second uses a separate path dependency
copy, adds an argument to tokenize and exports a new concrete function.
It requires E0061 in the unchanged caller, verifies the rebuilt lexer
archive, then repairs the caller and traps the new definition on a
private executable copy. Each probe checks the final no-op. The harness
matches cached Cargo stderr to prior receipts and checks fresh nonces,
worker identity, exact submission counts and service timestamps.
Compiler and worker paths are trusted local inputs. Rebuild and repin
after changes, including changes behind the wrapper.
