# GPU source specialization and Rust ADT metadata

Run `just source-types` from the GX10 project Nix shell after the
[matched release setup](../crate-batch/README.md#measurement) and
[worker setup](../source-rlib/README.md#run). The check uses the pinned
`520023de9` stock compiler and the fork in separate consumer trials.
A direct invocation targeting the stock compiler is

```sh
out=$(mktemp -d "$PWD/runs/types.XXXXXX")
stock="$PWD/runs/control/rust/build/host/stage1"
RUSTC_GPU_SOURCE_RLIB=warehouse RUSTC_GPU_REQUIRE_SOURCE_RLIB=1 \
    RUSTC_GPU_SOURCE_TYPES=1 RUSTC_GPU_SOURCE_ABI=520023de9 \
    RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc --sysroot "$stock" \
    candidates/whole-instances/choose.rs --edition=2021 --crate-name=warehouse \
    --crate-type=rlib -O -Cembed-bitcode=no -Ccodegen-units=1 \
    --emit=dep-info,metadata,link --out-dir "$out"
"$stock/bin/rustc" candidates/whole-instances/choose_client.rs --edition=2021 -O \
    --extern subject="$out/libwarehouse.rlib" -o "$out/client"
"$out/client" > "$out/values"
```

## Source to native code

The SRC3 input has the [SRC2 frame shape](../source-rlib/README.md#single-device-submission).
The magic and profile namespace distinguish the two grammars. The driver
sends only a namespace and source bytes, then receives the native AArch64
ELF with its interface, or one diagnostic. All of these stages run on device.

1. The line-parallel lexer produces tokens. One [catalog](catalog.hpp)
   lane resolves signatures, variants, lexical capture sets and roots.
   Source offsets identify names and body ranges. Target rules are compiled
   into the kernels. The little-endian AArch64 scalar sizes and alignments
   are 1, 2, 4 and 8. Pointers are eight bytes. The device computes each
   field's offset, trailing padding, discriminant bits and whether two ABI
   registers are required. Nominal IDs remain distinct from storage layouts.
2. The [specializer](instantiate.hpp) checks every declaration, including
   dead functions, with symbolic generic parameters. It tracks enum uses
   and moves separately, so a discriminant test leaves its input usable.
   The next pass assigns one lane per reachable
   instance in the current frontier. It parses each specialized body into
   postorder HIR, infers the type argument from concrete operands, checks
   every use and records nested calls. A single lane interns the next
   frontier in caller and expression order and patches call indices. The
   frontier starts with public functions only. Equal keys share a body.
   Capturing closures are lifted to private functions with scalar arguments
   for the immutable captured values. This avoids materializing Rust's
   by-reference closure environment in these closed, nonescaping calls.
3. [HIR lowering](../whole-hir/compile.hpp) uses one lane per specialized
   body and emits typed MIR for scalar pairs, constructor stores, projections,
   tag checks and calls. The shared optimizer and native backend assign a
   block per item. The ELF string table extends the SRC2 rows with private
   instance identities, closure parents and a single layout table. Private
   symbols have a deterministic instance suffix.

## Metadata and checks

The [driver](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library/types.rs)
decodes and validates the final records. The CPU resolves declaration
names, loads dependencies, writes dep-info, encodes metadata and packages
the object. No original source expressions enter rustc. The SRC3 metadata
session retains `no_std` and prepares only declaration tables. A dedicated
provider encodes the GPU's one-byte discriminants as trivial constants.
For `choose.rs`, rustc has four literal anonymous constants and one
tuple variant constructor key for declaration-derived CTFE. Body type
checking, ordinary MIR construction, borrow checking, optimized MIR and
host monomorphization have fatal guards. Exported functions have SRC2's
safe Rust foreign-item semantics. The enum declarations are real Rust
ADTs usable by ordinary imported paths and patterns.

[The check](check_types.py) compares every reachable instance with
`-Zprint-mono-items` and checks sizes and alignments with
`-Zprint-type-sizes`. The diagnostic disables MIR inlining to expose
closure identities. The actual timed compiler invocations retain their
normal inlining behavior except for the common materialization rule.
The lifted closure environment is compared by behavior. Private record
field offsets and the enum map have independent expected values.
Each of the two consumers emits 131,072 records checked byte for byte.
Disposable BRK probes prove execution of every GPU function. Separate
safe wrong-result, missing-edge, bad-substitution, shadowing and tag
controls exercise the oracles before any potentially invalid object is
executed. Process and rustc query traces cover both combined and metadata
requests. Nsight and CUDA sanitizer runs replay the exact captured worker
request. The cold timings are one launch each in fixed stock, disabled, GPU with stock ABI, then GPU with fork ABI order. They are diagnostics only, excluding the
consumer build and execution.

## Limits

This is an experimental, closed grammar for trusted input. Use a single
`#![no_std]` file with explicit signatures, a single tail expression per
body, unsigned scalars and direct calls. Generic functions have one
`T: Copy` parameter and private visibility. Types precede use in signatures.
Public enums use explicit `repr(u8)` or `repr(i8)` tags and optional single
`u8` payloads. Private `repr(C)` tuple records have two Copy scalar fields
in nondecreasing alignment and fit in eight bytes. One local unary closure
may precede the tail expression of a nongeneric function and capture up
to two scalar arguments. Closures require explicit argument and return
types. No general trait solving, macro expansion, drop semantics or public
generic metadata is implemented. Unsupported programs are outside the
validation contract. Only reachable specializations undergo MIR lowering
and arithmetic checking. Lint parity is incomplete and some invalid Rust
can pass. Always retain an independent stock validation run.

The source, HIR and per-function limits from
[the original source mode](../whole-source/README.md#residency-and-bounds)
apply. This mode further caps declarations and reachable instances at 128
and the byte-derived slot bound, nominal types and variants per enum at
eight, and calls per body at 32. Small frontiers leave many lanes idle.
Cold initialization costs and kernel times are reported separately in
Hyp H-51baa0af.
