# Resolved iterator to Cargo

Use `nix-shell --run 'just iterator-fused'` on GX10 after preparing
the [pinned build pair](../typed-declarations/) and the bootstrap
sysroots required by the [resident drivers](../iterator-driver/).

The [worker](compiler.cuh) combines three experiments in a single
device region. It [infers local types](../iterator-infer/) from resolved
QIN4 plus the checked external declaration indices. It then lowers
bodies, checks the [parallel request graph](../iterator-batch/), selects
AArch64 code, [optimizes fragments](../iterator-quality/) and builds an
ELF object. The three experiments share the same device arenas. The
normal path requires one input transfer and one terminal transfer.

The [screen](run.py) builds the unmodified compiler package with the
frozen release flags. The only selected crate is rustc_lexer. It emits
29 callable definitions with a private ABI. Host rustc still expands
and resolves the source and compiles the ABI adapter and metadata.
The other crates and final linker remain on CPU. The archive exposes
only the tested API. The private code traps on panic. Whole-library
import, arbitrary generic callers and native metadata are open problems.

The setup check builds a separate stock target for the locked dependency
fingerprint. Its wall time is recorded as pin_ns outside individual
builds, along with worker and reader construction. Empty-target cold
measurements start before reading core declarations and launching three
helper processes. They end after Cargo returns. Teardown is recorded
separately. Steady measurements keep the same processes and use a new
target for every clean build. Both screens shuffle all four policies
and discard one warmup group. The matched CPU worker uses the same
algorithms with sequential loops. The disabled fork runs the regular
compiler without a worker. Generated program time includes launch and
2,048 input copies.

Cargo timing reports supply dependency order and rounded unit intervals.
Driver timestamps measure when the serial service accepts a dispatch.
The metadata publication timestamp follows the checked archive and
dependency-file copies. A separate one-shot replay must match the
input and normalized object before host provider and device profiles
are accepted. The edit journey uses an isolated copy of the original
source. It checks changes to execution and native text, API breakage,
repair, diagnostics, invalidation of an unrelated dependency and no-op
rebuilds. Only independently ready units can exercise multi-unit batching.
