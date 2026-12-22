# Single-session typed lexer input

Run `nix-shell --run 'just typed-declarations'` on GX10 after preparing
the [pinned compiler pair and registry](../query-input/README.md) and
building the modified driver. The [harness](run.py) compares a single
QIN5 export with separate [QIN4](../resolved-declarations/README.md) and
[QIN3](../typed-analysis/README.md) exports of the same crate. The
measurement ends at projection. It excludes device execution, object
generation and Cargo linking.

## Host work and validation

Set `RUSTC_GPU_QUERY_INPUT` to a new file and `RUSTC_GPU_QUERY_JOINT=1`.
The [fork](../resident-mir/rust/compiler/rustc_driver_impl/src/query_input.rs)
runs expansion, resolution and HIR lowering. It gathers the QIN4 syntax,
declarations and dependency candidates, then walks local type checking
roots in the same session. Inference, trait selection, closure capture
analysis and match ergonomics all run on the host. The
[structural encoder](../resident-mir/rust/compiler/rustc_driver_impl/src/query_input/structure.rs)
reads local expression and pattern facts from `TypeckResults`. Local
field declarations retain their QIN4 written type edges. Only the
older QIN3 syntax projection replaces these edges with rendered
`type_of` strings. External signatures still use the QIN4 text format.

The driver returns immediately after export. Its typed provider overrides
reject whole analysis, THIR bodies, local MIR construction, promotion,
const MIR, borrow checking, drop queries, optimized MIR and mono item
collection. Type checking can use lexical scopes. No solved loan sets,
drop decisions, MIR or machine instructions are exported. The resolved-only
QIN4 mode still prohibits local type checking.

The producer cross-checks each closure's environment arity and compares
the exported capture slots and use kinds against a separate walk of body
owners. With `RUSTC_GPU_QUERY_FAULT=capture` it removes a capture before
the comparison. The `thir`, `mir` and `loan` faults request the actual
forbidden providers. These failures precede file creation. The
[decoder](image.py) also checks the captures against binding IDs, projected
types and the environment tuple in the type graph. The stock comparison
uses a separate rustc process. The frozen Rust 2018 closures capture whole
locals, so this workload alone does not exercise projected captures.

## QIN5 layout

All words are little-endian u32. The QIN4 header magic changes to
`QIN5`. The twelve-word QIN3 table appears immediately before the string
pool. Its words 4 and 5 are selected crate and definition indices for
type-dependent sites. Direct function paths retain their resolved
definition and function type. Words 0, 1, 3, 6 and 7 hold diagnostic
string offsets. Structural typing uses numeric IDs. QIN4 declarations
and candidates follow the aligned string pool as before.

Next come nine tables in the following order. Each starts with a row
count. Node indices address the dense HIR array. Ranges are zero-based
starts and counts. Type IDs start at one with zero for an absent type.
Crate numbers refer to the image's crate inventory. Definition indices
are meaningful only with their crate and that precise compiler build.

| Table | Words per row, in order |
|---|---|
| types | tag, auxiliary value, crate, definition, parameter start, count |
| parameters | kind, value, auxiliary value |
| sites | unadjusted type, final type, substitution start, count, one row per node |
| adjustments | node, kind, detail, target type, overloaded method crate, definition |
| bindings | node, canonical binding node, inferred mode, mutable binding bit, type |
| patterns | node, implicit dereference kind, source type |
| captures | local closure definition, slot, binding node, use, root type, place type, environment field type, projection start, count, mutable place bit, path node, cause node |
| projections | operation, field index, variant index, resulting type |
| fields | node, zero-based field index including expression and pattern fields |

* Type tags 1–17 encode bool, char, signed, unsigned, float, str, never,
  tuple, reference, raw pointer, ADT, function item, closure, function
  pointer, parameter, slice and single-trait object. Objects carry the
  principal trait definition, binder arity, object region and trait arguments
  in that order. Numeric detail follows the fork's enum
  order. Integers start with pointer width then 8, 16, 32, 64 and 128.
  Floats start at 16 bits. Pointer and reference detail is mutability.
  A type parameter index is interpreted in its generic owner's context.
* Parameter kind 1 links to an earlier type or a site substitution's
  type. Kinds 2–5 are erased, static, early parameter and bound region.
  Early parameters use their index. Bound regions use variable index
  and de Bruijn depth. A reference has a region followed by the referent.
  Type checking has already erased many regions. Written lifetimes and
  elisions survive separately as QIN4 syntax.
* Function items record binder arity. Function pointer arguments are the
  inputs followed by the result. Detail bits 0–3 encode Rust, RustCall,
  C and C-unwind as 1–4. Bits 4 and 5 mark unsafe and variadic signatures.
  Higher bits starting at bit 8 store binder arity. A closure's final
  type argument is its upvar tuple.
* Adjustment order follows type checking. Kinds 1–9 are never coercion,
  builtin, overloaded and pin dereference, reference, raw pointer and pin
  borrow, pointer coercion and generic reborrow. Borrow detail 0 means
  shared, 1 mutable and 2 two-phase mutable. Pointer coercions 1–8 are
  safe and unsafe reification, unsafe function pointer, safe and unsafe
  closure conversion, mut-to-const, array-to-pointer and unsizing.
  Pattern kinds 1–3 are builtin, overloaded and pin dereference.
* Binding modes 0–4 are value, ref, ref mut, pinned ref and pinned ref mut.
  The written mode is still present in syntax. Capture slots start at zero
  in `closure_min_captures_flattened` order. Uses 1–5 mean shared,
  unique immutable, mutable, by value and by use. Missing path or cause
  IDs use 2³²−1. Projection kinds 1–6 are dereference, field, index,
  subslice, opaque cast and unsafe binder unwrap.

The format targets the pinned lexer. Unsupported types, const generic
arguments, regions and function pointer ABIs fail before publication.
The tables describe typing and captures. Building executable control flow,
reconstructing borrows, deciding drops and generating code remain separate
compiler work.
