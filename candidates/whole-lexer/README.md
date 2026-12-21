# GPU7 · full rustc_lexer dependency

Run `just whole-lexer` inside the project Nix shell on GX10 after
[preparing both pinned release compilers](../crate-batch/README.md#measurement).
Use the frozen offline Cargo inputs and rebuilt workers. This diagnostic
uses direct rustc invocations on registry sources. It checks the source
files against the locked archives. It requests the same release profile
and default unwinding for the lexer and unicode-xid. The ordinary client
uses neither the selected compiler modes nor a GPU runtime.

Select `RUSTC_GPU_WHOLE=rustc_lexer RUSTC_GPU_INSTANCES=1 RUSTC_GPU_WIDE=rustc_lexer`
with `RUSTC_GPU_BACKEND="$PWD/runs/whole"` or `RUSTC_GPU_BACKEND=llvm`
for the matched LLVM policy. Pass an explicit crate name, lib type and
`-Cembed-bitcode=no` for direct library builds.
Compile unicode-xid with [GPU6](../whole-instances/README.md) first.
Both libraries use its materialization rule. This changes which
functions rustc keeps in the library compared with default inlining.
Generic functions like `unescape_str<F>` and the iterator returned by
`tokenize` can still instantiate in the client. The execution probes
patch disposable binaries to prove native calls to `first_token`,
`is_id_start`, `unescape_char` and `scan_escape`.

## Compilation

The [fork](../resident-mir/rust/compiler/rustc_driver_impl/src/gpu/whole/wide.rs)
retains CPU frontend, borrow checking, optimized MIR production, mono
collection and partitioning, generic instantiation, layout, ABI,
constant evaluation, symbol names and metadata. GPU7 accepts concrete
MIR with indexed places, allocations and edges. The earlier GPU6
template experiment remains selectable for generic specialization.
Identical internal copies across CGUs share one definition in the
single output. An independently invoked LLVM control with prepopulation
and LLVM inlining disabled supplies the definition inventory before
dead code removal.

A validated upload includes all bodies, layout and call descriptors,
constant images, relocatable allocation pointers and imports. The
[device compiler](compile.hpp) specializes switches on known values,
propagates unique constants, simplifies power-of-two division, walks
the reachable CFG to a fixed point and removes unreachable blocks and
adjacent jumps. Independent blocks process functions. Lanes inside each
block analyze operations, count uses, select code and encode fragments.
Dedicated callee-saved registers hold the most frequently used eligible
scalar locals. Address-taken values, aggregates, arguments, ABI pairs
and indirect results keep stack storage. The GPU computes frame layout,
stages arguments and aggregate sources, handles x8 indirect results,
decodes Rust niche tags, lowers multiway control flow and emits native
code with AArch64 branch and symbol fixups. Device ELF layout and
parallel section emission include constant pointers with addends and
one unwind FDE per function. Only final object bytes and counters return
through mapped output. CPU rustc still packages the archive and builds
and links the consumer.

The worker launches one 128-thread block per item in the body kernels.
Only function entries do body work. Static allocation and import entries
also participate in ELF layout. The trace reports elapsed kernel times
in a separate single-request replay. The recorded rustc invocations
include cold process and CUDA startup. Client timings include startup,
formatting and stdout transfer. They are single diagnostic observations.
See Hyp H-0de71d2b for measurements and gate outcomes.

## Limits

This is a research compiler for a restricted subset of optimized MIR
on little-endian Linux AArch64. Its [wire checks](image.hpp) bound index
access for the trusted local compiler. This protocol assumes correct
Rust typing and ABI facts. There is no hostile-worker isolation. Limits
include 512 or 1024 symbols, 1024 locals and blocks per body, 128-byte
ordinary operands with up to 16-byte alignment, 32 switch cases, eight
integer argument registers, two integer stack slots and eight SIMD
argument registers. The [iterator extension](../source-itertools/README.md)
permits local storage and byte copies through 8192 bytes. The device counts all instructions and
relocations, including variable-length constant loads, entry prologues
and argument copies. If any fragment exceeds 192 words or 16 relocations,
the compiler returns a capacity error before object layout. No partial
object reaches the linker. Direct checks compile a 32-arm switch with
full-width constants and a six-argument prologue with six 128-byte
indirect inputs. The shared service gate injects both inputs alongside
healthy requests. The GPU7 frame pointer names the saved FP/LR pair at
SP + 16, just above the two outgoing stack slots. A separate leaf walker
checks the chain across a ten-argument call. Do not select this
path for arbitrary Rust, foreign ABIs, float arithmetic, general dynamic
dispatch, trait upcasting, inline assembly, arbitrary drops or statics.

The default library unwind contract allows ordinary propagation through generated frames.
It rejects active cleanup edges and termination landing pads. The separate
[source-args](../source-args/README.md) selector enables active library cleanup.
It can remove cleanup chains classified as no-ops by rustc or proven
inert by following simple instantiated destructor paths. This covers
the iterator of booleans. A negative fixture drops a guard with an
observable write. The panic fixture verifies the source location, one
caller guard and a successful catch. These checks cover one exercised
panic path and static unwind records for all emitted functions.
