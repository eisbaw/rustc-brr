# Resolved HIR to AArch64 ELF

Run `just whole-hir` inside the project Nix shell on GX10 after preparing
the [matched stage 1 release compilers](../crate-batch/README.md#measurement).
Use [the inventory model](inventory.rs) for a direct invocation.

```sh
RUSTC_GPU_WHOLE=warehouse RUSTC_GPU_HIR=1 RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc --crate-name warehouse \
    -Cembed-bitcode=no --crate-type rlib --edition 2021 -O -Ccodegen-units=1 \
    candidates/whole-hir/inventory.rs
```

The marked crate goes to a single worker process. Set the backend to
`llvm` to keep the selection and inlining policy while running host rustc.
Remove all three variables for the disabled fork. Keep overflow checks,
debug info and incremental compilation off for the selected rlib. The
[whole backend](../whole-backend/README.md) restrictions also apply.
An unsupported input in a selected crate fails the build.

## Data boundary

After parsing, expansion and resolution, the driver traverses HIR before
`full_analysis`. The [encoder](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/hir.rs)
collects rustc symbol names, signature syntax, lexical binding IDs, literal
suffixes, explicit local annotations, expression edges and span keys. The
original spans stay with rustc. The encoder has no query for inferred
expression types, borrow results, optimized MIR or mono items. It maps
desugared while loops back to condition and body edges.

[HIR1](image.hpp) has a six-word header, 12-word function descriptors,
NUL-terminated symbols and six-word nodes with one-based child indices.
The worker checks framing, postorder subtree contiguity and index bounds
before uploading once. It reserves disjoint regions from node counts. Each
function gets five potential instructions per node plus five for up to
three bool masks, the result copy and return. Every other node needs at
most one local layout and a block boundary per potential instruction.
This avoids a host size pass at a substantial memory cost.

The [device compiler](compile.hpp) traverses each tree with an explicit
stack, one lane per function. It infers let types and context-constrained
literal types, checks signatures and nested expressions including dead
arms, and constructs locals, terminators, branch targets and call
continuations. Arguments are evaluated left to right. Primitive compound
assignments evaluate their right side before reading the destination.
The device masks incoming bool arguments down to bit zero. At a join,
definite initialization is the intersection of both arms while possible
writes and moves use union. A loop condition runs at least once. The
body can execute zero times. Prohibiting moves in loops and immutable
outer-binding writes in loops keeps initialization monotonic around
backedges.

The result is a device-only [GPU4](../typed-mir/README.md) image.
Optimization, live-range analysis, register allocation, instruction
selection, unwind data and ELF construction follow on the same stream.
The layout kernel handles one crate. The other backend kernels distribute
functions over blocks and operations within a block. There is no host
decision or copy between kernels. A failed lane records its first error
and an atomic minimum selects the lowest failing function. Later kernels
skip the rejected image. Publication writes either the ELF or a diagnostic
with function, node and reason to mapped pages. A digest binds those bytes
to the request to catch accidental replay in a trusted local session.

rustc resolves diagnostic keys against the retained owner and span before
CPU analysis. For success it holds the checked object privately while
running ordinary host `full_analysis` and `finish_and_emit_metadata`.
Those passes still type check, construct and check host MIR, run borrowck
and lints, and can perform monomorphization queries. Metadata is host
generated. The GPU supplies the only native object linked into the archive
under the host-declared symbols. An error during host validation prevents
object installation. There is no second compiler request and no native
LLVM fallback for the selected crate.

## Supported inputs

- Plain safe Rust free functions with no attributes, type or const
  parameters, explicit lifetime parameters or predicates. Up to three
  inputs. Direct calls inside the same crate. Return a scalar or unit.
- Scalars are bool, u32, u64 and usize. Use a suffix on a literal if the
  left operand, enclosing return, annotation or parameter supplies no
  concrete type. Inference is directional and deliberately incomplete.
- Simple bindings, sequential blocks, tails, assignment and compound
  updates, if expressions, while loops, comparisons, addition, subtraction,
  multiplication and bitwise AND, OR and XOR.
- Direct shared and mutable references to u64 as parameters. Dereference
  a named local for reads or writes. Inferred direct lets transfer mutable
  ownership. A direct call reborrows the original binding. References
  cannot escape, be reassigned, participate in branch results or be moved
  in loops. The reservation mask excludes overlapping uses, conservatively
  rejecting valid two-phase reborrows such as `take(p, *p)`.
- No fresh local borrows, slices, bounds panics, division, method dispatch,
  traits, generics, user-defined types, explicit return or early loop exits.
  The worker implements a restricted ownership check. Rust's host checks
  remain necessary for general validity and metadata.
- At most 32 named bindings including arguments, 384 nodes per function,
  96 nested expression edges, 8192 functions and 65536 nodes per crate.
  A worker handles one crate per process. Many functions can run in
  parallel, but seven functions use only seven lanes during tree traversal.

## Verification and cost

[The gate](check_hir.py) compares pristine, disabled, selected LLVM and GPU
release builds. It checks all archive symbols against the linked client,
exact native object bytes, independent arithmetic and stateful Python
models, edits under unchanged symbols, stale and forged replies, malformed
trees, host lint failure and matching primary spans for five invalid
programs. A forged acceptance must fail the early diagnostic gate even
when CPU borrowck subsequently rejects the source. It runs CUDA memcheck,
synccheck and racecheck on valid and rejected requests and verifies the
complete kernel and copy sequence with Nsight Systems replay.

The [GX10 observation](../../hyp/evidence/E-5d318373-a5f3-44a5-8b3f-02ece53dbc1e.md)
records a slowdown in both single-sample direct compiler runs. The 512
function case took 525 ms versus 285 ms pristine. Its six replay kernels
totaled 0.588 ms. Device residency alone does not remove process startup,
CUDA initialization, scratch allocation, host validation or metadata
costs. The worker's `check_lower_ms` event is inside the second
`times_ms` interval, including launch delays. The measurement does not
establish Cargo throughput or a speedup.
