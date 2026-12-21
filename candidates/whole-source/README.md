# Rust source to AArch64 ELF on GX10

The fork has an experimental native object entry that returns before
argument expansion or a rustc compiler session. The GPU gets the file
contents and crate name. It produces the entire object, including symbol
names, relocations and unwind tables. The [SRC2 library entry](../source-rlib/README.md)
adds GPU-generated function signatures and host metadata encoding.

## Run

After [building and pinning the release fork](../crate-batch/README.md#measurement),
run these commands in the GX10 project Nix shell. The opt-in entry accepts
the exact flag order below and a native little-endian AArch64 GNU/Linux
driver. Use distinct input and output paths in a trusted working directory.

```sh
just whole-source
RUSTC_GPU_SOURCE=1 RUSTC_GPU_REQUIRE_SOURCE=1 RUSTC_GPU_BACKEND="$PWD/runs/whole" \
    runs/candidate/rust/build/host/stage1/bin/rustc \
    candidates/whole-hir/inventory.rs --crate-name=warehouse --crate-type=lib \
    --edition=2021 -O -Ccodegen-units=1 --emit=obj -o runs/warehouse.o
nm runs/warehouse.o
```

The [driver](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/source.rs)
validates settings and reads up to 256 KiB plus one overflow byte. Supply
a regular file and a distinct output path. Opening a FIFO can block before
the file type check. The driver frames one worker request, verifies the
receipt, ELF header, ordered section extents and text flags, then installs
the completed object by rename. These checks detect malformed replies and
mixups. They do not authenticate the worker or verify code semantics.
The backend executable must be trusted. The guard `RUSTC_GPU_REQUIRE_SOURCE`
makes entry into the usual compiler fatal. It is also tested with the GPU
selector disabled.

The object uses the pinned compiler's Rust calling convention for this
subset. An export name consists of `g`, a two-digit decimal crate name
length, the crate name, an underscore and the function name. Private
functions have hidden ELF visibility. The [test client generator](check_source.py)
uses `extern "Rust"`, `#[link_name="g09warehouse_simulate"]` and
`-Clink-arg=…`. There is no rlib, automatic Rust symbol mangling,
cross-crate type information or stable ABI. CPU rustc and the linker
build the independent consumers.

## Residency and bounds

SRC1 consists of six little-endian u32 words (magic, frame words, source
byte length, crate name byte length, two zeros), ASCII crate name, raw
file bytes and zero padding to a word boundary. CPU memory reservations
and grid bounds depend on file length only.

1. [Device lexing](lex.hpp) assigns a lane to each line start.
   Ordered warp ballot scans compact declaration tokens. A
   [crate-wide index](../source-queries/README.md) resolves functions
   and private unsigned constants. A block evaluates dependent constant
   expressions before body parsing.
2. [Parallel body parsing](parse.hpp) uses an explicit stack and
   precedence climbing. A lane owns one function, including binding IDs,
   lexical scopes, call resolution, forward references and symbols.
   The final indexing kernel checks the aggregate node limit and
   computes disjoint scratch offsets before allowing HIR compilation.
3. [Device HIR compilation](../whole-hir/compile.hpp) infers expression
   types, checks initialization, reference moves and reborrows, then
   builds typed MIR. Diagnostics identify an input byte offset. The
   host formats this as a line and byte column. Errors prevent ELF output.
4. [GPU4](../typed-mir/README.md) runs optimization, liveness, allocation,
   selection and object construction. A final CUDA kernel writes the ELF
   or diagnostic and counters to mapped host memory. No CPU pass receives
   HIR, MIR, an item count or a sizing request along the way.

This is a research compiler for a restricted Rust 2021 grammar. Use the
[HIR subset](../whole-hir/README.md#supported-inputs) with ASCII source,
ordinary line comments, decimal literals (optional u32, u64 or usize
suffix), primitive bindings, direct calls, if/else blocks and while loops.
The parser accepts simple local assignment and dereference stores in
statement position. It rejects macros, module imports, attributes, block
comments, generics, user types, explicit return, fresh borrows and
unsupported operators. There is no macro expansion or standard library
lookup. Limits are 256 KiB source, 63 bytes per identifier, 2,048
functions, 384 HIR nodes per function, 65,536 per file, 96 parser frames,
three arguments and 32 binding IDs per function including shadowed names.

This implementation cannot replace rustc for language validation.
Inference is directional and some legal reborrows are rejected.
Unsigned arithmetic is checked at intermediate results in literal
expressions and straight-line local assignments. Mutable constant facts
are discarded across branches and backedges. Overflow beyond these
limits can still escape the check. Rust lint and diagnostic parity
is incomplete. Use stock rustc as the independent validation reference.

## Evidence

[GX10 direct-source experiment](../../hyp/evidence/E-56554e11-c370-4d6b-9b9a-d524a6ec6f5c.md)
compares measured objects from pristine rustc, the disabled fork and the
source entry. Both LLVM controls use `-Zcross-crate-inline-threshold=never`
to materialize public exports. The driver guard and exact raw request
comparison are separate from the Nsight and CUDA sanitizer worker
replays. Traps prove execution and zero-result mutations exercise each
oracle. Cold wall times include process startup. Runtime observations
include printing and process launch.

The 512-function case used 512 active functions in 2,048 slots. Logs
print active counts separately from the launch capacity. The reservation
for the output alone was 442 MB. Parallel declaration indexing took
0.293 ms compared with 12.381 ms for the previous serial scan of the same
source. Replayed ELF bytes matched. Direct cold compiler time was 572 ms
against 276 ms pristine in one observation. This path has no demonstrated
Cargo speedup.
