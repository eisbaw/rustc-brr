# Resolved declarations before local type checking

On GX10, prepare the pinned release compiler pair with `just control` and
`just candidate` in the Nix development shell. Use the measureme tools
and registry sources from the [query input experiment](../query-input/README.md). Run
`nix-shell --run 'just resolved-declarations'`. Each run writes fresh
inputs, provider traces, commands, fault diagnostics and `results.json` in
a new `runs/resolved-declarations-*` directory. This measures a compiler
input boundary. There is no native code emission in this experiment.

## CPU work and candidate scope

The fork runs expansion, resolution and HIR lowering. It indexes source
spans, identities, syntax, visibility, declarations and metadata from
dependencies. [The producer](../resident-mir/rust/compiler/rustc_driver_impl/src/query_input/declarations.rs)
collects method spellings and considers all matching methods in the
following external containers.

* Inherent impls of referenced structs and enums
* Referenced and in-scope traits
* Incoherent impls of primitive `str` and `char` in dependencies

This deliberate overapproximation for rustc_lexer 0.1.0 retains competing
declarations. Local impl methods are present as ordinary HIR owners.
An external signature is the generic definition's rustc debug text,
without call-site substitutions. Dependency type, signature and generic
queries execute on the host. A query guard and a separate self-profile
check keep local analysis, type checking and MIR off the resolved path.
The independent QIN3 control uses local type checking. Only after capture
does the harness check that every QIN3 method target occurs in the
resolved declaration set. Neither inference nor overload selection is
implemented here.

The candidate inventory excludes general autoderef search, arbitrary
primitive receivers and blanket impl enumeration. Generic bounds,
opaque types, attributes, hygiene, reexports, private method eligibility
and unconstrained inference still need compiler support. The
`empty_operands` histogram includes valid leaf nodes as well as payloads
that require future work. Consumers must reject forms they do not
understand. These files are disposable and tied to the exact fork.

## QIN4 layout

Set `RUSTC_GPU_QUERY_INPUT` to a new file and `RUSTC_GPU_QUERY_DECLS=1`.
The [decoder](image.py) shows exact offsets. The layout through the string
pool matches [QIN2](../resident-analysis/README.md) with magic `QIN4`.
The pool is padded to four-byte alignment. It is followed by a little
endian u32 candidate count, one four-word declaration per node and
nine words per external method. All local indices are crate-local.
Each referenced crate number maps to a stable ID and dependency hash.

* Declaration words are the definition index (MAX for none), enclosing
  module, visibility and detail string offset. MAX is 2³²−1. For visibility,
  MAX means public, MAX−1 means unknown and any smaller value names the
  restricting module. This covers functions, modules, constants, structs,
  enums and fields. A root public function must also be in module zero.
  This alone cannot establish effective visibility in nested modules.
* Candidate words are crate, method index, container index, trait bit,
  method name, definition path, receiver or trait, signature and generic
  parameter count. Text words are string pool offsets. There is no
  selected method index on a method call.
* Ordered operands include pattern fields, variant fields and their
  written types. Variant payloads hold shape (1 unit, 2 tuple, 3 struct),
  local definition and constructor or MAX. Binding auxiliary words identify
  the canonical pattern. Closure edges include all parameter patterns
  and the body, with capture clause in the second payload word. Let
  statement flags identify initializer and type edges independently.
  Written cast targets, branch targets, path arguments and elided
  lifetimes remain available even where the old projection omitted edges.

## Verification and timing

[The oracle](oracle.py) compares pristine and fork HIR debug trees,
normalizing sysroot identities, then checks the dense representation
against that tree. It also checks local spans and edits one implicit
lifetime tag. Separate prepublication faults switch a candidate path,
change a lifetime tag and force local type checking. All must fail
without a QIN file or requested metadata. A pristine caller imports a
public root and must fail with E0603 on the equal-width crate-private edit.

The metadata-only dependencies are built separately. Six shuffled rounds
per format compare process time through input writing and the inner
preparation timer. The first round is excluded from medians. Diagnostic
profiles are collected separately and checked for input equality.
[The CUDA probe](upload.cu) reads an input into pinned memory, measures
one warmup and 31 uploads using CUDA events and synchronized wall time,
then checks a complete readback once. Setup and total probe process time
appear separately. These transfer samples do not measure a persistent
compiler, Cargo latency or any speedup.
