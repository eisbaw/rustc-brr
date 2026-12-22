# Cargo edits with both native code generators

Use an empty checkout on GX10 with the [prepared release pair and offline
dependencies](../lexer-replay/README.md). Run from the checkout root.

```sh
nix-shell --run 'just compiler-replay'
```

The recipe restores the private compiler bundle and rebuilds the native
workers and client. It shares the verified stage1 toolchains and registry.
Each run creates a new directory under `runs/`. Only runs with a populated
`checkout` in `results.json` verify a clean checkout before and after the
campaign. The Python entry point without `--clean` is for development
using already built workers.

## What changes during the test

The benchmark named `compiler` counts identifiers with rustc_lexer. It
has four Cargo units. Only the lexer and its consumer use the
[combined worker](../compiler-program/README.md). The host still prepares
the inputs, publishes the archive and links. The lexer uses the four
forwarding bodies in LPB1 metadata. The separate
[place comparison](../lexer-places/) and [instance inventory](../lexer-instances/)
do not supply bodies to this experiment.

The [edit sequence](edits.py) patches Cargo to a writable copy of the
locked lexer. Three repetitions start in independent target directories
for pristine rustc, the disabled fork and both schedules under both input
policies. Each repetition primes all units. The leaf edit adds seven to
the result. The library edit changes tokenization on a single character.
Each edit is undone before the next. Making `tokenize` private must
invalidate the consumer with E0603 while leaving native lexer instructions
unchanged. Restoring visibility must repair the build. Clean pristine
targets independently check both edits, the diagnostic and the repair.
Cargo's fresh flags, wrapper dispatches, physical worker logs, outputs
and selected symbol traps provide separate checks.

Cargo sees the consumer's compiler settings, including the worker path and
digest, so it can check environment dependencies across invocations.
A no-op must leave the archive and binary intact without a worker call.
A leaf-only rebuild checks its dependency against the last archive accepted
at that path by the same service. After timing, the test substitutes the
older lexer archive and its own matching digest. It preserves the file
timestamp to exercise the service's check. The retry restores the bytes
and must reproduce the clean edited output. This assumes trusted local
clients and exclusive use of each target directory.

The separate registry-source trials follow the
[empty-target protocol](../compiler-program/README.md) with one warmup
and three paired observations. Cold totals include startup of the selected
service. Edits use persistent services. Runtime samples include process
launch and use an amplified input pinned to CPU 6. The screen does not
meet the [confirmation protocol](../../TESTING.md).
