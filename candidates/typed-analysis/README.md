# Native compilation after host type checking

TASK-068 remains open. On the unchanged rustc_lexer 0.1.0, the device built
a normal control-flow graph over all 2,190 typed HIR expressions. The
executable lowering accepted 13 of 67 roots, up from eight in the
[resolved HIR screen](../resident-analysis/README.md). The first remaining
failure is `Cursor::nth_char`. The complete input publishes no object,
metadata or rlib. All timings below are development screens.

## Reproduce

Use the [QIN1 environment](../query-input/README.md) with the incremental
stage 1 compiler, pristine control, measureme tools and frozen registry
sources already provisioned on GX10. Run from the repository root.

```sh
nix-shell --run 'just build'
nix-shell --run 'just query-input'
nix-shell --run 'just resident-analysis'
nix-shell --run 'just typed-analysis'
```

[run.py](run.py) records commands, extra environment, status, wall times,
source reductions, images, compiler profiles, native objects where
available and comparison outputs in a fresh `runs/typed-analysis-*/`.
The shared [harness](../resident-analysis/run.py) uses one job and one CGU,
Rust 2018, `-O -Cpanic=abort -Cembed-bitcode=no`. Stock and development
compilers have separate sysroots. Both compile unicode-xid 0.2.6 through
LLVM before the timed runs. The development dependency uses the same
materialization policy as the resolved HIR screen. This run leaves the
optional pinned upstream ABI switch off.

## Boundary and verification

1. The [driver](../resident-mir/rust/compiler/rustc_driver_impl/src/query_input/typed.rs)
   runs `typeck_root` for each root before handoff. The CPU resolves
   operators and methods, performs inference, and supplies substitutions
   and adjustments. Provider replacements forbid whole analysis, THIR
   creation, MIR, MIR borrow checking, drop queries and mono collection.
   Two faults force `mir_built` and `mir_borrowck` separately. Each must
   fail before producing an image. The driver stops after writing the
   image. The worker has no rustc callbacks. Errors on the explicit generic
   mismatch and the wrong return type are E0308 on the host before transfer.
2. `RUSTC_GPU_QUERY_TYPED=1` selects QIN3. It extends QIN2 with syntax edges
   for loops, exits, guards, field accesses, casts and aggregate operands,
   including declaration order and field types for named structs. Between
   imports and strings are twelve little-endian u32 words per HIR node.
   They hold original and adjusted type strings, scalar tag, adjustment
   chain, selected crate, definition and path, generic arguments, one-based
   field index, root, local ADT definition and reference kind. Strings are
   offsets into the intern pool. Type and path rendering is specific to
   the pinned compiler. These are trusted images with size and index checks.
3. Build the [shared worker](../resident-analysis/worker.cu) with
   `-DTYPED_HIR`. It requires QIN3 and skips the QIN2 inference sweeps.
   [flow.cuh](flow.cuh) constructs normal evaluation edges on the device.
   Per owner one lane builds edges using continuations for conditions,
   short circuits, loops, exits, matches and guards. Up to 128 lanes then
   solve backward liveness over up to 64 local bindings until convergence.
   This graph models whole-place uses and simple binding and assignment
   kills. Patterns remain symbolic. Closure bodies have separate exits.
   The graph omits unwind, projected move paths, implicit destructor
   accesses and full pattern and capture semantics.
4. The restricted executable pass consumes typed HIR and scalar tags in
   the same submission. It constructs its own instruction graph, checks
   selected local method identity and applies host-supplied u32 and u64
   generic substitutions. The direct mutable-loan checker solves live-in
   on this forward-branch graph per loan. It allows borrowing the same
   local in the other arm of [branch.rs](branch.rs). The invalid overlap
   example reproduces E0499 at bytes [76, 82). The template selection
   fixture has two conditional drops, removed for the scalar instances.
   These checks do not implement general lifetime inference or drop glue.
   Full-graph local liveness is independently measured and does not
   certify executable borrow checking.
5. [views.cuh](views.cuh) recognizes the declaration shape `(usize, Chars)`
   through the local ADT definition and ordered field types. A borrowed
   string or iterator is an address and byte count. The worker lowers
   selected standard-library methods such as `str::len`, `str::chars`,
   `Chars::as_str` and iterator clone directly over these slots. The test
   ABI returns aggregates through a caller-supplied pointer using
   declaration order. [caller.rs](caller.rs) tests `new`, `prev`, `is_eof`,
   `len_consumed` and `chars` against the original stock Cursor, including
   multibyte strings and empty input. It also checks manually advanced
   views at every character boundary. Renaming the module and type must
   preserve every object byte. Reordering the field declarations must
   reject publication. This ABI does not establish rustc layout equivalence.
6. The device plans ELF and selects AArch64 instructions before returning
   status and any final bytes. Each request uses one input copy, one stream,
   six ordered kernel launches and one terminal synchronization. A separate
   diagnostic pass reads CFG, instructions and timestamps. CPU and CUDA
   must agree byte for byte on graphs, checked instructions and any object.
   [verify.py](verify.py) checks the liveness equations and compares
   adjusted types with stock THIR by owner and local ID, ignoring crate
   hashes and dependency-local definition indices across sysroots. These
   are host-inferred types transported through the worker. The stock
   consumer also repeats the resolved screen's scalar, Mode and Unicode
   checks across 1,112,064 Unicode scalar values. It runs the shared
   [enum transfer tests](../resident-analysis/README.md#scope-of-verification).
   The executable pass tracks moves per binding independently of the
   liveness comparison. It assumes non-Copy enums without destructors
   and rejects enum captures.

## GX10 observations

Run `runs/typed-analysis-x08mp1w7` on fork source corresponding to
`66c55a2a7` used CUDA `sm_121`. The QIN1 and QIN2 regression runs were
`runs/query-input-q5be9821` and `runs/resident-analysis-fyoqc21r`.
The full image has 1,041,889 bytes and SHA-256
`3db35854453401d17871d8ffdfe9e73371078e2039f3ca1c73f382c6f26a356f`.

| Subject | Stock object ms | CPU total ms | GPU total ms | Warm CPU µs | Warm GPU µs | ELF bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full lexer, rejected | 154.188 | 88.318 | 604.414 | 262.750 | 1301.863 | — |
| Whitespace | 19.592 | 29.310 | 566.461 | 1.008 | 96.592 | 1472 |
| Mode | 20.906 | 25.765 | 540.131 | 2.416 | 125.663 | 2013 |
| Identifier | 24.713 | 34.962 | 577.406 | 10.032 | 239.359 | 3634 |
| Scalar | 23.268 | 38.086 | 556.459 | 6.240 | 224.831 | 2425 |
| Cursor views | 20.129 | 41.512 | 557.464 | 3.088 | 131.871 | 1317 |
| Branch | 16.776 | 24.651 | 571.140 | 1.456 | 139.007 | 865 |

Totals are single observations from source through object or rejection,
including compiler startup, host analysis, packing, file handoff, cold
worker startup, transfers and publication. Timings exclude consumer builds
and diagnostic checks. Warm values are medians of five iterations after
one warm-up, starting at an already prepared input, including transfer and
host-visible completion. They exclude allocation and disk I/O. Every CUDA
case was slower than the same CPU schedule.

The full GPU cut spent 50.761 ms preparing the input, including 34.402 ms
inside the type-checking and result-packing loop. The diagnostic worker
used a 3,810,883-byte explicit arena excluding the mapped reply, runtime
and stacks. The queue held one source request. All 67 executable lowering
intervals overlapped at peak, including fast rejections. This does not
measure occupancy or concurrent compilation of multiple crates.

The profile counted 67 host type-checking roots and no forbidden provider.
All 2,159 comparable stock expression scopes matched after normalization.
The image contained 528 adjusted expressions, 308 type-dependent selections
and 341 expression sites with generic arguments. The device graph had 329
points with a second nonzero successor and 2,273 with live locals. Among
74 bodies, seven were nested closures. The 54 failing roots comprised 39
unsupported owners, 14 signatures and one unsupported type. Definition 14
at node 2522 needs a two-argument receiver signature, a cloned iterator,
UTF-8 iteration through `nth` and `Option<char>::unwrap_or`. The separate
generic Window control also remains unsupported. A complete library would
additionally need general MIR and region analysis, specialization, CTFE
allocations, opaque type handling, exported MIR and metadata. No metadata
timing or whole-library speedup can be inferred from these results.
