# Mixed registry libraries

This separate release workspace pins unmodified registry versions of rustc_lexer
and regex-syntax. The classify application counts whitespace, regex metacharacters,
escapable characters and ASCII word bytes in the supplied text. Its `--check`
mode tests all 1,112,064 Unicode scalars and all 256 bytes against independent
predicates. The original frozen benchmark suite remains separate.

After [preparing the matched compilers](../crate-batch/README.md), sync the
sources and run `just pin-inputs` locally. In the GX10 Nix shell run
`just prepare` once with network access to populate both Cargo caches. Run
`just worker batch` after updating native sources, then `just real-rust`,
which also rebuilds the flat worker. The test uses fresh offline Cargo targets.
For a manual build from the repository root in that shell use

```sh
export RUSTC="$PWD/runs/candidate/rust/build/host/stage1/bin/rustc"
export RUSTC_GPU_RLIB=regex_syntax::is_meta_character,regex_syntax::is_escapeable_character,regex_syntax::is_word_byte,rustc_lexer::is_whitespace
export RUSTC_GPU_BACKEND="$PWD/runs/worker"
export CARGO_TARGET_DIR="$(mktemp -d)"
cargo build --frozen --release --manifest-path candidates/real-rust/Cargo.toml
"$CARGO_TARGET_DIR/release/classify" 'a^ >_9雪'
"$CARGO_TARGET_DIR/release/classify" --check
unset RUSTC RUSTC_GPU_RLIB RUSTC_GPU_BACKEND CARGO_TARGET_DIR
```

The example prints `1 1 3 3`. Use a new target for each worker or selector
configuration. Cargo may skip dep-info checks on immutable registry packages.

## What runs where

Each selected crate produces one request, in HIR order. The three regex
predicates exercise multiway character switches, unsigned byte ranges,
a direct call to the selected metacharacter predicate and the standard
`char::is_ascii` diagnostic item. The host lowers that item to a comparison
against 128. Only shared borrows of immutable character values are represented
by value. Other calls outside the selected graph, projections and byte
arithmetic fail. GPU5 adds the byte type and unsigned comparisons. The
AArch64 selector masks the incoming register to its declared width.

The CPU still performs parsing, type and borrow checking, MIR preparation,
metadata and monomorphization queries, packing, archive assembly, the remaining
LLVM code generation in both libraries, unicode-xid, the consumer and linking.
`RUSTC_GPU_BACKEND=llvm` keeps the same forced no-inline attributes with LLVM
definitions. The other CPU controls use the pristine compiler and unselected
fork. Only the four selected definitions use the alternate backend.

[The harness](../../tools/real_rust.py) captures independent requests and
replies under `runs/real-rust-*/`, checks each rlib against its worker and the
flat reference, and verifies symbols in the linked application. rustc compares
the ordered global export table against the request, rejecting responses for
different symbols. That check cannot distinguish stale code with identical
symbol names. The harness also exercises native calls with nonzero high bits,
edited versus clean consumer builds and explicit rejections. Instrumented
build durations include Python capture overhead. Service startup is separate.
These runs diagnose dispatch and correctness. Use paired repeated builds
without capture for speedup estimates.

## Reusing the graph

From another harness with `tools/` on the Python import path and a verified
compiler and worker manifest, pass a fresh run directory and environment
overrides to `trial`. The reference run captures the actual flat-worker bytes.
Subsequent clean builds call workers directly. Each run verifies archives
and exhaustive results after recording the Cargo interval.

```python
from real_rust import CPU, environment, trial

trial(root, "flat", dict(environment(CPU), FLAT_THREADS="1"), capture=True)
result = trial(root, "candidate", environment(worker_path), root / "flat")
```
