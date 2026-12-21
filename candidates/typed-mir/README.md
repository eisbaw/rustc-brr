# GPU4 · early typed MIR

Run `just typed-mir` from the GX10 Nix shell after
[building and pinning the fork and workers](../crate-batch/README.md). Select a whole library with
`RUSTC_GPU_WHOLE=crate_name RUSTC_GPU_BACKEND=$PWD/runs/whole RUSTC_GPU_OPTIMIZE=1 RUSTC_GPU_TYPED=1`.
Specify an explicit crate name, rlib type and `-Cembed-bitcode=no`. The matched fork with backend
`llvm` uses the same early cut. The worker-only toggle `GPU_TYPED_NO_OPT=1`
keeps the input identical and skips the optimization kernel.
The previous GPU2 and GPU3 experiments remain selectable without GPU4.

## Boundary

The fork still parses, expands, resolves, type checks, builds and borrow
checks MIR, elaborates drops, inlines, runs required passes and final CFG
cleanup, validates MIR, discovers mono items, resolves Rust layout and ABI,
evaluates constants and encodes a flat indexed request. See the 18 disabled
passes in `rustc_driver_impl/src/lib.rs`. CPU rustc packages metadata and the
returned object in the archive. A separate CPU compiler and native linker
build each consumer. This does not move HIR lowering or the Rust frontend
onto the GPU. Selected, unsupported libraries fail instead of using LLVM.

The GPU4 layout extends [GPU3](../whole-memory/README.md) with the same
header, symbol indices, local descriptors and five-word operands. Tag 10
stores four little-endian u32 limbs, tag 11 a local static index, tag 12 a
zero-filled value. Tags 8 and 9 are places. The encoder checks pointer-niche
Option layouts against rustc before using the payload or the null tag.
The raw address of a projected place needs no pointee-width load. An
Assert with no index/length pair names the arithmetic panic lang item.
This same image can be filled from device-generated typed instructions.

One validated upload feeds all kernels. Each function gets its own block
with 128 threads. Parallel optimization marks ambiguous, partial, escaping
and call-written definitions. Only full unaliased unique scalar definitions
with literal values propagate, assuming rustc's definite initialization.
Each rewrite round reads immutable per-function facts with barriers between
rounds. Twelve rounds cap compile time. No dynamic load, mutable store,
call or panic on an unproved edge is removed. Constant unsigned powers of
two use shift/mask. For other divisors with dividends up to 32 bits the
upper half of a 64-bit reciprocal product gives the exact quotient. See
[the proof and transformations](optimize.hpp).

The [allocator](../whole-regalloc/README.md) recomputes liveness over the
transformed CFG. Device selection emits AArch64 code, stack probes at each
4 KiB page and full unwind records for the generated frames. The size pass
and byte writer use the same [CFI encoder](unwind.hpp). The CIE uses zR
with a PC-relative signed 32-bit pointer. Each FDE relocates to a function
and describes the SP-based CFA, x19–x28 save pairs, FP/LR and every return.
UnwindAction::Continue needs no personality. Cleanup and Terminate require
contracts the compiler cannot yet encode and are rejected. ELF section
layout and relocation writing precede a single mapped publication of the
object and counters. No intermediate device buffer is inspected on the CPU.

## Evidence and bounds

`check_typed.py` compares stock release, matched early LLVM, GPU with
optimizations off, and GPU with optimizations on. All use one codegen
unit, default unwinding, MIR inlining with thresholds 120 and 1000 (hint)
and disabled inferred cross-crate inlining. Explicit inline annotations
still apply. The test checks for linked native calls and definitions.
The elevated hint threshold keeps adler2 helpers in the supported ABI
subset. This is diagnostic rlib compilation outside the frozen Cargo
suite. The test stores exact commands' inputs, compiler identity, objects,
Nsight traces, disassembly, execution output, panic hooks and nanosecond
samples under `runs/typed-mir-*`. Timing a direct rustc launch includes
worker startup and teardown. Trace and sanitizer replays are separate.
CUDA events can include host launch delays. Active grid dimensions do
not establish SM occupancy.

The subset includes up to three explicit arguments, scalar and supported
pair Rust ABIs, up to 1024 locals, individual values up to 64 bytes, and
a conservative 32 KiB unallocated frame bound. It supports unsigned integer
arithmetic and selected wide bit operations, private immutable static
addresses, direct calls and known panic imports. It excludes general
enums, indirect calls, arbitrary wide arithmetic, floating point,
signed arithmetic, general external calls, landing pads and destructors.
This is a trusted compiler interface with wire bounds checks. A valid
typed Rust program and matching alias, ABI and MIR guarantees are required.
A dynamically indexed local array must occupy the whole temporary,
directly or through a single-field wrapper. The encoded stride and
allocation size constrain the generated address calculation. The native
bounds panic path remains responsible for ordinary safe Rust indexing.
Run [whole-audit](../whole-backend/README.md#stress-checks) for large
frames, unwind recovery and deliberately malformed operands.

GX10 release evidence for fork `eb654e6d8` is in Hyp H-12ebe887 and
`runs/typed-mir-cn13vdep`. GPU4 passed the Unicode interval oracle,
65,536 table outputs, resumed checksums, state mutation and 4099 mixed
cases. The native store deletion control failed with exit 101 as expected.
Two panics propagated through generated frames and dropped two caller
witnesses. The negative Vec example failed early on a DropGlue shim and
does not isolate validation of a cleanup edge. Large stack probes were
checked in disassembly. Runtime unwinding was exercised on smaller frames.

In single cold rustc observations, state, Unicode and Adler each took
335–360 ms with GPU4. Matched LLVM took 36–61 ms. The table took 635 ms
with GPU4 and 645 ms with matched LLVM. Native median execution time
was 2.75–27.92 times the stock compiler's output. All four miss the
runtime gate. This is feasibility evidence only.
