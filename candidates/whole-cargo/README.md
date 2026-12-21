# Two complete dependencies in a Cargo release build

In the project Nix shell on GX10, after [preparing the pinned release
compilers](../crate-batch/README.md#measurement) and the frozen offline
[corpus](../../benchmarks/README.md), run `just whole-cargo`. This builds
the worker, checks its source fingerprint and runs all activation,
correctness, rejection, timing and trace checks. For an individual build
afterward run the following in a shell without other GPU settings.

```sh
out=$(mktemp -d "$PWD/runs/direct-cargo-XXXXXXXX")
RUSTC="$PWD/runs/candidate/rust/build/host/stage1/bin/rustc" \
RUSTC_GPU_WHOLE=unicode_xid,rustc_lexer \
RUSTC_GPU_INSTANCES=1 RUSTC_GPU_WIDE=rustc_lexer \
RUSTC_GPU_BACKEND="$PWD/runs/whole" CARGO_TARGET_DIR="$out" RUSTFLAGS="" \
    cargo build --manifest-path benchmarks/Cargo.toml --frozen --jobs 8 \
    --profile release --package compiler --message-format=json-render-diagnostics
"$out/release/compiler" 'fn main() { let answer = 42; }'
"$out/release/compiler" 'αβ á'
```

The expected outputs are 16 and 8. Use `RUSTC_GPU_BACKEND=llvm` with
the same other settings for the matched LLVM policy. Unset the GPU
variables to disable the experiment. Selected debug or incremental
compilation is unsupported.

## Compiler boundary

The selector accepts comma-separated unique Rust crate identifiers.
The same membership check controls driver options, function attributes
and dispatch. The fork uses explicit library names and types. It disables
inferred cross-crate inlining for selected libraries and forces eligible
local nongeneric functions and methods with default or hinted inlining to
remain out of line. This also applies to the matched LLVM run. The ordinary
release profile, inputs and job count stay fixed.

[GPU6](../whole-instances/README.md) processes the Unicode library's
generic templates and rustc-provided substitution facts.
[GPU7](../whole-lexer/README.md) receives wider concrete MIR for the
lexer. Each process submits one complete library and receives the final
object. The CPU runs the frontend, MIR queries, mono collection, layout
and metadata work, archiving, LLVM compilation of bench_input and compiler
(including downstream iterator code), and the native link. These Cargo
modes are separate from the [raw-source compiler](../whole-source/README.md).

The selected executable is a file dependency. Backend and selector
environment changes are tracked before rustc writes dep-info. A wrapper's
underlying worker, a remote daemon and worker-only settings are outside
that dependency. Use a fresh target and an identified backend for changes
behind a wrapper or at the same path. The harness clears ambient GPU
options. Ordinary Cargo cache hits replay compiler stderr, including old
receipt lines. Check freshness and actual worker invocations together.

## Verification

The [graph helper](graph.py) checks captured object bytes and both
driver receipts against the native archive members. An independent
consumer probe traps one linked function in a private executable copy
at a time. Both GPU and matched LLVM must reach first_token on ASCII and
Unicode. Non-ASCII start and continuation inputs each trap their own
XID predicate. ASCII still works with either predicate trapped. The
symbol multiplicity check applies to those three entry points.

The [gate](check_cargo.py) checks independent release edits, a no-op,
same-target backend switches, invalid selectors, a swapped response and
a successful mixed build rejected for its missing second dispatch.
An additional cold [trace](profile_cargo.py) captures both CUDA processes
and all rustc stages during a single Cargo invocation. Each self-profile
label combines overlapping events of that type. Do not sum nested labels.
The GPU fraction uses the kernel interval union divided by Cargo wall
time in the same trace. It does not measure SM occupancy.

The [GX10 observation](../../hyp/evidence/E-55117ba4-6594-4033-b6e0-ad12a274c17c.md)
records the full evidence and raw samples. In three uninstrumented trials
after a warmup the cold median was 933 ms versus 390 ms pristine. The
two dependencies ran in order. The traced kernel union was 0.88 ms
during a 1,471 ms instrumented build. These samples diagnose overhead
in one package and do not establish a suite speedup.
