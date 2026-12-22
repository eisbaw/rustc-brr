# Native iterator in the frozen compiler package

Use the [paired GX10 compiler setup](../typed-declarations/README.md) and
the [frozen offline corpus](../../benchmarks/README.md). Stage sources and
run `nix-shell --run 'just sync pin-inputs'` on the source host. On GX10
run `nix-shell --run 'just iterator-cargo'`. The [driver](run.py)
rebuilds the CPU and CUDA workers and records their identity. A successful
run writes `results.json` in the printed directory.

## What executes

Cargo builds the unmodified compiler package from empty targets with
eight jobs, 16 release codegen units, default unwind and empty Rust flags.
A [wrapper](../lexer-delivery/wrapper.py) intercepts rustc_lexer. The
pinned fork parses, expands, resolves and type-checks that crate including
capture inference. The [iterator compiler](../lexer-iterator/README.md)
receives a single typed image and returns a single AArch64 object with
29 definitions. Both iterator entry names include a fresh request nonce.
Only this crate enters the worker. There is no cross-crate GPU overlap.

Stock rustc compiles the original token type declarations and derives,
the [ABI adapter](adapter.rs), Unicode wrappers and the
[payload decoder](../lexer-delivery/decode.rs). It also supplies the
metadata, the rest of the graph and linking. The adapter implements
the Rust-facing iterator type. Its constructor and each call to next
invoke the two generated functions. Exhaustion, tokenization and
advancement are implemented by the compiled lexer. The native code has
abort-only traps on unsupported panic paths even though Cargo requests
the normal release profile. The restricted library exposes only the
subset needed by this client. It cannot replace the complete crate.

## Reading the screen

Each series has one warmup group and three shuffled measured groups.
The baseline is pristine Cargo, followed in the report by the disabled
fork and the two matching algorithms. The cold series launches a fresh
worker in each selected build. In the shared series each service lives
across Cargo builds. Report startup separately. Each submitted request
allocates new compiler state. Wall time includes dispatch, the typed
export, worker, host encoding, archive validation and final linking.
The prior dependency identity build and construction of the research
compilers are outside the timed interval. Program timing is separate
on core 6 with 2,048 copies of the input and includes process launch.

The driver checks the unchanged client, a Unicode case and a single
letter. It tests a public BIAS change and a no-op on the frozen graph.
A separate path dependency copy changes the closure, reverts it, hides
the public entry and repairs it. The probe checks actual machine text
independently of symbol names and runs a fresh stock reference. It
also challenges the emitted archive, a forbidden MIR request, the
input lifetime bound and a client which outlives its input. An independent
trace replays the typed projection and device request. Timings are
exploratory for this package only.
