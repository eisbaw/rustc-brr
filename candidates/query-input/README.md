# Resolved Rust input for native GPU queries

TASK-066 measures the handoff immediately after rustc expansion. The
[driver](../resident-mir/rust/compiler/rustc_driver_impl/src/lib.rs) selects
[query_input.rs](../resident-mir/rust/compiler/rustc_driver_impl/src/query_input.rs)
when `RUSTC_GPU_QUERY_INPUT` names a fresh output file. It stops before the
after-expansion callback, dependency file, analysis and backend. The only
GPU work here is validating a single uploaded image. No generated metadata,
object, inferred substitution, local type-check result, MIR or loan answer
appears in this interface.

## Run on GX10

Use the development fork with its existing incremental build cache. This
requires the pristine stage1 compiler under `runs/control`, the Cargo
registry sources pinned by [real-rust](../real-rust/Cargo.lock), the
measureme `crox` binary used by [query-schedule](../query-schedule/README.md),
and the installed CUDA toolkit. From the project root run

```sh
nix-shell --run 'just build'
nix-shell --run 'just query-input'
```

The runner writes a fresh `runs/query-input-*/` directory. Each subject
gets a pristine metadata compile, an upstream `-Zunpretty=hir-tree` dump,
one instrumented fork invocation and five unprofiled invocations. All six
images must agree byte for byte. `result.json` in each subject directory
includes counts, hashes, raw preparation and process times, provider
counts, dependency generic query keys and upload measurements. The
directory also retains exact commands, outputs and the measureme trace.
The fork's diagnostic tree is only created for the instrumented run.
Nothing reads that tree to prepare the image.

Preparation starts after `resolver_for_lowering` and includes whole-crate
HIR lowering, collecting the tables, validation and encoding. Process
times include startup, parsing, expansion and writing the result. CUDA
times are the medians of 31 copies after one warm-up, from a pinned host
buffer, with separate event and synchronization wall times. They exclude
context setup, allocation, file I/O, pinning and the subsequent validation
kernel. None of these measurements estimates a Cargo build speedup.

## Host contract and comparisons

Expansion and lowering need name resolution, early lint checks, AST
indexing, language items, dependency visibility, attributes, module
children and external generic declarations. The runner records the
actual provider list. In these two fixtures the observed `generics_of`
requests read core metadata. Local providers for generics, signatures,
types, analysis, body checking, region scopes, THIR, MIR, borrowing and
mono collection are replaced by fatal tripwires. This also catches
unintentional use of `iter_local_def_id`, which forces analysis.
Closure inference roots follow definition parents without calling the
type checker. Lexical nesting and traits in scope are syntax facts.
Region scopes and lifetimes inferred by analysis remain unavailable.

The stock and diagnostic owner trees must agree after normalizing
build-specific crate suffixes, upstream dependency definition indices
and owner fingerprints. Dependency paths, all local indices, body syntax
and printed spans remain in this comparison. The runner independently
decodes the wire tables and compares owner ranges, intra-owner parents,
body roots, closure and anonymous constant parents, generic definitions
and argument edges. It also checks local byte positions and hygiene
contexts for stock records with matching directly named HIR IDs and
spans. The full tree comparison covers additional synthetic syntax.

The diagnostic inventory reads the stock HIR lifetime syntax. Implicit
path lifetimes use tag 5, while both explicit `'_` and named lifetimes
use tag 1. It reconstructs nested definition parents from stock paths.
For unicode_xid, the development compiler reads the same input rmeta
with `-Zls=root`. Its stable crate ID and 128-bit hash must agree with
the wire record. The two compiler sysroots have different metadata.
Outside timing, the runner changes a constant parent, an implicit lifetime
tag, a stable ID bit and a hash reference in separate copies. Each must
fail its own check. The `rejections` entries in `result.json` identify
the changed words and diagnostics.

The harness triggers a forbidden host type-check, swaps crate identities
and removes a root before publication. Each invocation must fail with its
specific diagnostic and produce neither image nor metadata. A separate
GPU check uses an incorrect expected crate ID. The kernel checks the
expected root count, crate identity and structural index ranges, returning
only a status word. The binary format is internal to this pinned fork.
The checks assume a trusted producer.

## QIN1 wire layout

All integer fields are little-endian u32. The magic bytes `QIN1` precede
eight counts for crates, owners, nodes, bodies, arguments, trait candidates,
string bytes and source files in that order. The tables follow in the
order below. String references are byte offsets into the final NUL-terminated
UTF-8 string pool. Offset zero is the empty string. Dense node indices
address the complete crate, while definition indices are crate-relative.

| Table | Fields in order |
| --- | --- |
| Crate | crate number, stable ID low and high halves, name, dependency hash |
| Owner | local definition, parent definition, first node, length, definition kind |
| Node | owner, HIR local ID, dense parent, span low and high bytes, syntax context, node kind, opcode, name or literal or operator, auxiliary index, target kind, target crate, target index, first trait candidate, trait count, span parent |
| Body | definition, parent definition, inference root, declaration node, value node, parameter count, definition kind |
| Argument | path segment node, syntax node, kind |
| Trait candidate | use node, trait crate, trait definition |
| Local file | first byte, end byte, source name, source hash |

Missing parents or auxiliary indices use `u32::MAX`. Auxiliary indices
identify an impl's self-type node or a generic, lifetime or closure
definition. Target kinds 0 through 6 mean absent, definition, local node,
Self parameter, Self alias, Self constructor and other resolution text.
Type-relative paths retain the base and segment syntax without resolving
a method. Argument kinds 1 through 5 mean lifetime, type, const, explicit
inference placeholder and implicit lifetime. The node tags describe
expressions, syntax types, patterns, generic parameters, const arguments
and statements. This is an indexed projection for compiler research.
Further semantic work needs additional variant payloads, ordered operand
roles, attributes and external declaration data. An owner match alone
does not establish that a device can type-check the crate.
