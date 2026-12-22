# Preparing typed lexer input

Run `nix-shell --run 'just lexer-packing'` on GX10 after preparing
the [paired release toolchains](../typed-declarations/README.md).
The [driver](run.py) pins the experiment to CPU 6 after building the
workers. It shuffles four modes for each of the original and edited
unescape implementations. One warmup precedes five groups of new
compiler processes.

* Standard QIN4 and QIN5 keep the original diagnostic paths.
* Canonical QIN4 uses defining paths for the declaration inventory.
* Fast QIN5 sets `RUSTC_GPU_QUERY_FAST=1` with
  `RUSTC_GPU_QUERY_JOINT=1`. Both declarations and typed expressions
  use defining paths. A per-export cache maps repeated compiler types,
  generic argument lists and selected definitions to string offsets.

The fast path changes diagnostic spellings. Compare numeric and structural
facts, including every adjustment, argument and capture, then compare
all 74 lowered bodies on the CPU. Run both encodings through the
[parallel escape compiler](../lexer-parallel/), compare the exact
AArch64 objects across CPU and CUDA, and exercise each through a stock
client. Check changed behavior, entry traps, conflicting loans, altered
core identity, provider refusals and a separate CUDA trace.
The comparison covers trusted inputs for this pinned release. It does
not validate arbitrary type names or foreign signatures.

`prepare_us` runs from the export callback to the encoded image. It
excludes parsing, expansion, resolution and writing the result. Inspect
the independent self-profile for `resolver_for_lowering_raw`. In separate
`RUSTC_GPU_QUERY_TIMING=1` processes, declaration collection overlaps
the HIR walk and declaration completion has its own timer. Query and
rendering times are inside the typed phase. `process_us` includes the
full compiler invocation. `process_sum_us` is an estimate adding that
median to one cold worker invocation. Warm worker samples include both
copies. The region ends at a private object. It omits archive production,
linking and Cargo. CPU rustc still provides inference and captures.
