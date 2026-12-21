# Multi-file Rust predicates compiled on GX10

Run `just source-unicode` in the GX10 Nix shell after
[building and pinning the release fork](../crate-batch/README.md#measurement),
preparing the [frozen dependencies](../../benchmarks/README.md) and
rebuilding `just worker batch flat` after native changes. The test uses
the actual source files of unicode-xid 0.2.6. It verifies the Cargo
archive checksum and compares registry files with that archive first.

For a direct library build targeting the fork's sysroot use

```sh
out=$(mktemp -d "$PWD/runs/xid.XXXXXX")
RUSTC_GPU_SOURCE_RLIB=unicode_xid RUSTC_GPU_REQUIRE_SOURCE_RLIB=1 \
    RUSTC_GPU_SOURCE_BUNDLE="$PWD/candidates/source-unicode/slice.tmpl" \
    RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc \
    ~/.cargo/registry/src/*/unicode-xid-0.2.6/src/lib.rs \
    --edition=2015 --crate-name unicode_xid --crate-type=lib \
    -O -Cembed-bitcode=no -Ccodegen-units=16 -Cstrip=debuginfo \
    --cfg 'feature="default"' --cap-lints allow \
    --emit=dep-info,metadata,link --out-dir "$out"
```

For the pristine compiler client set the [explicit upstream metadata
target](../source-rlib/README.md) and pass its sysroot together. Omit
the strict tripwire in a mixed graph. The selected library still rejects
an unsupported invocation. This experiment runs direct compilations.
It exercises same-path edits through explicit driver calls. Automatic
Cargo freshness, service lifetime and lexer integration have separate
gates.

## Input and execution

SRC4 replaces the single source in SRC2 with a packed file bundle.
Two little-endian u32 values count the files and encode the active
configuration. Each file has u32 name and payload lengths followed by
its stem and unmodified bytes. The root comes first, sorted sibling
Rust files next and the generic template last. The namespace binds
the entire bundle. The GPU produces an active-file mask. The driver
writes those dependencies and conservatively adds inactive siblings,
since even an inactive edit changes the request. The input directory
must remain stable while building. File additions and removals require
a clean build.

1. [Device lexing and resolution](modules.hpp) handle line comments,
   literals, attributes, cfg exclusions, the imported module and nested
   paths, a public constant tuple, and a trait with required predicates
   and an implementation on char.
2. [Device lowering](lower.hpp) assigns one lane per item, translating
   short-circuit predicates, slice calls and closure captures to indexed
   typed MIR. Static slice descriptors hold relocatable pointers and
   lengths. Each slice search owns a specialized generic body and a
   closure with projections selected from its element layout.
3. [The reusable template](slice.tmpl) is a hand translation of
   rust-lang/rust 520023de9, library/core/src/slice/mod.rs:3000,
   binary_search_by. It keeps the binary search loop, including the
   final comparison, and projects the result to is_ok. Its input type
   and callback are unbound until device specialization. The integer
   select becomes a branch, so the matched LLVM inventory includes five
   select and drop helpers with no separate device counterpart. The
   template has explicit bounds checks before applying the closure.
   An intersection over incoming CFG edges checks definite assignment
   of named operands through loops and conditional branches.
4. The shared optimizer, register allocator, AArch64 selector and ELF
   writer execute on device. The single final reply contains native
   code, data, relocations and an API4 declaration record in the string
   table. A diagnostic replaces the ELF on rejection.
5. The [driver](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library/bundle.rs)
   uses rustc's metadata machinery for trait declarations, an impl
   header and a device-produced tuple value. The method records have
   real definition IDs, signatures, trait associations, symbol names
   and export entries. They have no host function bodies or Rust MIR.
   The tuple uses rustc's trivial constant representation. The host
   writes dep-info, metadata and the archive. CPU rustc builds the
   caller and links the executable.

## Checks and boundaries

The harness expands literal ranges independently and compares every
scalar against pinned pristine, matched materialization, and GPU
libraries with stock and fork consumers. It tests a generic trait
bound, invalid implementation type and version in a const context.
Individual traps in disposable copies prove execution. The measured
clients are left intact. The harness independently compares table bytes
and relocation targets, tests changed predicates and slice references,
and exercises a different closure on empty, singleton and duplicate
char slices. Separate process and query traces cover both emit modes.
Nsight and sanitizer replays use captured requests. Wall times are
single cold diagnostic observations. See Hyp H-3b8afe9a.

This is a restricted experimental grammar for trusted Rust and template
inputs. It supports the pinned two-level module structure, the frozen
cfg set excluding test and bench, one char trait, up to four boolean
methods in declaration order, unsigned triples of u32-sized values
stored as u64, and immutable char or char-pair slices. No general
macro expansion, lint parity, trait solver, arbitrary library routines
or user-defined ownership types are supported. The template is trusted
compiler input and requires the same care as compiler code. The host
must independently validate Rust outside this grammar. Malformed or
unsupported inputs can still be accepted. The compiler deliberately
materializes inline predicates and exposes no cross-crate body. This
changes the inlining policy from stock. Inputs are capped at 256 KiB,
eight files, four tables of 2,048 elements, 24 native items and
96 instructions, blocks and locals per function. The launch reserves
24 slots and 2,304 operations. Use the actual ELF inventory to count
definitions.
