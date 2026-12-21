# GPU6 · Whole-library generic MIR templates

From the repository Nix shell on GX10, after [pinning and building the
matched fork](../crate-batch/README.md), run `just whole-instances`. The
checker verifies the frozen unicode-xid 0.2.6 registry sources and compiles
them directly with release optimization, sixteen requested CGUs and the
default unwind policy. To select a library in an individual rustc invocation,
supply an explicit crate name, rlib type and `-Cembed-bitcode=no`, then set

```sh
export RUSTC_GPU_WHOLE=unicode_xid RUSTC_GPU_INSTANCES=1
export RUSTC_GPU_BACKEND="$PWD/runs/whole"
```

Select `RUSTC_GPU_BACKEND=llvm` for the same-fork policy control. For both
paths the driver disables inferred cross-crate inlining and materializes
ordinary local non-generic functions and methods with absent or hinted
inline attributes. Compiler-generated derives retain their normal policy.
This changes the release root set. Both explicitly hinted XID methods would
otherwise be copied into consumers. The test records the pristine and
matched inventories and pre-inline search calls.

## What runs where

* Rustc still performs the frontend, optimized MIR production, mono collection
  and partitioning, layout and ABI queries, const evaluation and trait
  resolution. It supplies symbol candidates and substitution facts for those
  candidates. It normalizes individual types, constants and callee argument
  tuples. It encodes each polymorphic body once from `tcx.instance_mir`.
  Calls name fact slots. Facts include resolved (template, argument tuple)
  keys, without native call or symbol offsets. A template with several
  bindings shares all its local type references, field descriptors, CFG and
  operation records. `pack_us` starts after collection and sorting.
* One transfer carries all templates, symbol candidates, allocation bytes,
  root flags and fact rows. The device checks for duplicate family and
  substitution keys. A gate shares one body between two independent
  roots and changes only the second substitution key to require the
  duplicate diagnostic. One CUDA block walks the graph to a fixed point
  from exported local non-generic functions. This is a second traversal of
  CPU-resolved edges, including referenced drop shims for inventory
  reconciliation. Missing and unreachable candidates reject the request.
  The GPU cannot invent keys omitted by rustc. Static data has its own
  checked relocation graph and is emitted with the discovered functions.
* The specialization kernel assigns a block per instance. It binds the
  shared template's local layouts, indexed strides, field and discriminant
  projections, constant operands, calls, argument/return ABI descriptors and
  proven no-op edges. Typed instructions are written into disjoint
  device-only regions. A separate device check validates the concrete ABI,
  blocks and operation widths before [typed optimization](../typed-mir/README.md),
  allocation, native selection and ELF assembly. The worker's second
  `times_ms` interval includes discovery through optimization. The returned
  native object is the only one in the rlib. Rustc still produces metadata
  and the archive, and CPU rustc and the system linker build the client.
* The two layouts of the core intrinsic share a template. A separate
  [fixture](choose.rs) exercises nested generic calls over u8, u16 and u64,
  nonsequential fieldless and payload tags, and signed discriminants.
  [The test](check_instances.py) checks concrete layout results, missing
  and unreachable keys, malformed type slots, exact mono inventories,
  pre-LLVM-DCE symbol sets, both table relocations and native executions.
  It traps each predicate and the generic search separately in disposable
  executable copies. Forced false returns must change the scalar results.
  An Nsight replay and three CUDA sanitizers operate on each recorded image.

## Limits

This is an experimental closed subset. It requires uniform block
reachability across a template's substitutions, at most three explicit
arguments, supported register layouts, direct calls and bounded projections.
It supports direct enum tags through eight bytes. Widening signed reads
and niche tag extraction are rejected. Only proven no-op drops and calls
that need no live cleanup are supported. Each immutable allocation supports
one zero-addend pointer relocation. Missing facts or unsupported constructs
fail the selected build. The local worker trusts compiler-supplied semantic
facts. This path does not cover arbitrary Rust or replace rustc's host
monomorphization queries.

Hyp H-feed924f holds GX10 measurements, compiler identity and raw evidence.
These are single direct invocations including startup. Client timings
include process launch and stdout. They cannot establish a Cargo speedup
or statistical runtime parity.
