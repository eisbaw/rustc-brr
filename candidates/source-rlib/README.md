# Rust source to typed native libraries on GX10

The [fork](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/library.rs)
passes the original Rust source to the GPU before host parsing. The device
builds the whole library and returns the function signatures in the same
AArch64 ELF that carries the code. A pinned stock Rust compiler can import
the resulting library using ordinary Rust paths.

## Run

Use the repository Nix shell on both machines. Follow the
[release bootstrap](../crate-batch/README.md#measurement). Run
`just sync pin-inputs` locally. On GX10 rebuild `just worker batch flat` after
native changes. Run `just source-rlib` on GX10 for the complete check. It
requires the pristine and matched release forks, measureme, Nsight Systems,
Compute Sanitizer, strace and the native binutils.

To build and run the original inventory simulation with the pristine
client compiler from the project root on GX10, use

```sh
out=$(mktemp -d "$PWD/runs/inventory.XXXXXX")
stock="$PWD/runs/control/rust/build/host/stage1"
RUSTC_GPU_SOURCE_RLIB=warehouse RUSTC_GPU_REQUIRE_SOURCE_RLIB=1 \
    RUSTC_GPU_SOURCE_ABI=520023de9 RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc --sysroot "$stock" \
    candidates/whole-hir/inventory.rs --edition=2021 --crate-name=warehouse \
    --crate-type=rlib -O -Cembed-bitcode=no -Ccodegen-units=1 \
    --emit=dep-info,metadata,link --out-dir "$out"
"$stock/bin/rustc" candidates/whole-hir/client.rs --edition=2021 -O \
    --extern subject="$out/libwarehouse.rlib" -o "$out/client"
"$out/client"
```

Omit `RUSTC_GPU_SOURCE_ABI` and `--sysroot` together for the fork's own
downstream compiler and standard library. The separate pinned target uses
the exact upstream version in the metadata session, including resolution
of sysroot dependencies and crate IDs. The check verifies the producer and
consumer builds, their common base and their sysroots. Rustc still checks
compatibility on every dependency. Changing a version field in a finished
artifact would leave incorrect dependency identities. The fork uses the
upstream metadata schema. There is no general compatibility guarantee
between different rustc revisions.

## Single device submission

SRC2 uses the [SRC1 grammar](../whole-source/README.md#residency-and-bounds)
and grid bounds. A 24-byte little-endian header carries magic, length in
words, source size, namespace size and two zeros. A 32-byte ASCII namespace
combines the stable rustc crate ID and a fingerprint of source and settings.
Raw source follows, padded with zeros to four-byte alignment. No item
counts, declaration text, layouts or precomputed bodies cross to the worker.

Each GPU parser lane emits a [typed name](export.hpp) and an adjacent
NUL-terminated row in ELF `.strtab`. The row supplies the source byte
index, visibility, arity, argument and result tags. The name binds the
same ABI to a crate and input. Type checking, MIR, optimization, allocation,
selection and ELF construction continue on device. The final mapped
publication carries either the complete object or a device diagnostic.
The host checks the request and result fingerprints, symbol and row
agreement, declaration identifiers at the supplied offsets, visibility
and contiguous text extents before publishing any output. These checks
detect mixups in a trusted process tree. They do not authenticate a worker
or validate the meaning of arbitrary machine code.

The driver registers the source in rustc's source map for diagnostics and
dependency tracking. It builds a declaration-only AST from public rows.
Each item is a safe foreign function of Rust ABI with a device-provided
link name. Consumers can call it directly or coerce it to a safe Rust
function pointer. This representation has foreign-item semantics. Private
functions have hidden symbols and no downstream declaration. The metadata
session checks the declarations, including resolution, dependency loading,
attributes, types, visibility and export queries. There are no local body
owners or MIR keys. Local body and mono collection providers abort if
requested. There are no generic exports. Rustc writes dep-info, encodes
metadata and packages the one object in a normal archive. A metadata-only
build still compiles and validates the whole device result, then discards
the object. No object is cached for the next build.

## Checks and limits

[The check](check_library.py) links 384 inventory scenarios and 512 seeded
functions against the pristine compiler, disabled fork and both GPU
metadata targets. The controls disable inferred cross-crate inlining.
It checks all public references and native definitions and exercises
missing submissions, malformed rows, stale identities, invalid client
types, a same-name dual import and mismatched caller and archive. Trap and
zero-result patches run only on disposable executable copies. It records
the host query trace and process tree for combined and metadata-only
invocations. Nsight and the three CUDA tools use byte-identical replay
outside the timings. [Hyp E-5940a1d9](../../hyp/evidence/E-5940a1d9-be61-499e-8d41-2e7df3055974.md) records evidence. Timings are single
cold diagnostic observations through library publication. They cannot
establish a Cargo speedup.

Use an explicit crate name and release Rust 2021 rlib on native AArch64
GNU/Linux with regular files in a private directory. The scope is the
bounded source language, direct native linking, and the settings tested
above. There is no general Rust validation, source macro expansion,
incremental compilation or bitcode. Shared library linkage is excluded
from this experiment. A standalone shared link probe against inventory
failed on PREL32 unwind relocations. The checks reject unsupported
targets, malformed device replies and aliases before output. A failed
command is never permission to reuse artifacts from an earlier build.
Metadata and archive publication are separate rustc operations. An I/O
failure can interrupt publication after an earlier output was installed.
