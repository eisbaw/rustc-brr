# Native AArch64 emission for unescape_char

On GX10, run `nix-shell --run 'just lexer-native'` with the pinned fork and
toolchain used by [lexer-mir](../lexer-mir/README.md). The measured unit starts
at a complete QIN5 typed declaration image from CPU rustc. Parsing, resolution,
type checking and capture inference have already happened. Each sample uploads
the image once and reads a single fixed-capacity result containing status,
discovered definitions and the object. Setup, projection, linking and execution
are separate costs. Worker samples alone cannot establish Cargo speedup.

The CPU and CUDA builds of `worker.cu` share the following passes.

1. Lower all 74 bodies into indexed instructions using lexer-mir. Trace each
   body's reachable PCs from its entry, including cleanup and match edges.
2. Walk local calls and callback dependencies from `unescape_char` on one lane.
   The frozen graph reaches nine bodies, including `scan_escape`, mode queries
   and two closures. A missing definition stops emission.
3. Use 64 lanes per requested body to select native instructions into disjoint
   fragments. Specialize core operations by pinned crate identity, DefId and
   concrete argument shapes. For example, `Iterator::next` advances the actual
   borrowed UTF-8 iterator. Error combinators conditionally call local closures.
4. Compute offsets per body, validate fragment edges and write the ELF section
   and symbol tables. Parallel encoding resolves PC-relative branches and
   local calls in a single text section. No runtime imports are required.

Only `gpu_unescape_char` is a C entry point. Its arguments are a pointer to a
valid UTF-8 string and its byte length. It returns two unsigned 64-bit words.
Success returns the Unicode scalar and zero. Failure returns the consumed byte
offset and one plus the zero-based EscapeError variant index. Other symbols
are exposed for execution checks and use private conventions. Arguments occupy
register pairs x0–x5, the closure environment uses x6–x7 and the result uses
x0–x1. Stack slots are 16 bytes per dense HIR local. A Chars pair holds the
current and end pointers. Mutable iterator references point to this pair.
Option stores payload and presence. Internal Result and ControlFlow store
payload and failure, which lets the two try operations preserve both words.

## Controls and limits

`worker input.qin output.o [repeats] [--all|--missing]` requires a fresh
destination. A rejected compilation exits 1 with diagnostics and no object.
`--missing` hides scan_escape from local resolution. `--all` requests the
whole library and currently rejects the constant owner EOF_CHAR. The harness
compares original and source-edited native programs against stock rustc and
checks each emitted symbol by trapping its entry.

Only trusted projections from the pinned fork and this workload are in scope.
The guards check framing, the entry ABI, selected core types, local targets
and code capacity. They do not validate arbitrary binary inputs or guarantee
correctness for arbitrary changes to Rust code. The explicit loan check compares
root places, binding positions and later uses. It rejects the injected second
mutable borrow at the conflicting span. The move check conservatively rejects a
second use site, even on disjoint paths. Neither implements general borrow
checking, loop-carried lifetimes, destructor semantics or unwind handling.
The target assumes panic abort, the observed scalar widths and ranges, and
two-word values. Other limits include at most 128 bodies, 4096 reachable PCs
per body, 48 words per fragment and a 128 KiB ELF buffer. No rlib or Cargo
metadata is emitted.
