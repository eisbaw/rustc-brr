# Reusing the frontend, CUDA and metadata processes

Prepare the [frozen iterator experiment](../iterator-cargo/README.md)
including the two matching stage0-sysroot directories in the bootstrap
trees. Run `nix-shell --run 'just iterator-driver'` on GX10 after
synchronizing and pinning the inputs. The [screen](run.py) builds two
private Rust compiler hosts, a small Cargo wrapper and the CPU and CUDA
workers. These are development tools. Their construction is excluded
from individual build times.

The [Cargo wrapper](client.rs) records crate launches with a local
[service](service.py) and executes pristine rustc for unselected crates.
One selected library uses three persistent processes.

1. A [compiler host](compiler.rs) linked to the fork invokes a new
   compiler session on the submitted source and dependency metadata.
   It writes a fresh typed image into private temporary memory-backed
   storage. The host retains type inference and capture analysis.
2. The [iterator backend](../lexer-iterator/README.md) compiles that
   image in a single submission. It receives a new nonce, allocates
   new arenas and writes an object with unique constructor and closure
   symbols. Only process lifetime and device context are reused.
3. Another compiler host linked to stock rustc supplies the ABI shim
   and metadata. Both hosts use the actual Cargo working directory and
   the same callbacks as the pinned rustc executable. The regular
   [archive checks](../lexer-delivery/wrapper.py) apply before publication.

Requests are serial. The service copies the typed image for diagnostics
before replying, then removes it from the shared location. Python,
filesystem operations, validation, archiving and CPU linking remain
inside the measured path. The identity checks cover a trusted local
experiment with pinned source and toolchain inputs.

Report the wall time from service launch through the first linked
build separately. Subsequent builds use empty targets with each
service already running. A separate GPU control retains just the
worker as in the previous screen. Compare one warmup and three measured
groups against that control, pristine rustc, the disabled fork and the
equivalent CPU schedule. Check the original, edit, revert, API break,
repair and no-op. Exercise a crossed object and change a private copy
of a live worker on disk. A separate one-shot profile and a forced
MIR rejection check the compiler boundary outside the timing groups.
The profile must match the resident image and normalized object.
No full-library or cross-crate concurrency claim is implied.
