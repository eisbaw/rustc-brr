# Resident optimization and native quality

Run `just device-ssa` in the GX10 development shell with the pinned release compiler,
pristine control and native workers. See [crate-batch](../crate-batch/README.md)
for restore and build. The experiment requires the CUDA tools, the frozen corpus
and CPU 9. Results live in the run's `result.json`. Hyp H-a84aa4e6 tracks the
prediction and raw measurements. This is a generated-code quality experiment.
It cannot establish an end-to-end Cargo speedup.

## Placement

The worker receives a single indexed image or source request. SRC2 and SRC3 go
through the device HIR builder, SRC4 goes through the bundle lowerer, GPU6
specializes instances and GPU4 supplies typed MIR. They converge on typed
optimization. GPU7 has a separate wide MIR simplifier. Both feed
[the optimizer](optimize.hpp), the typed or wide register allocator and
selector, then the existing ELF planner, relocation and unwind writer and final
publication. The compiler does not transfer an intermediate IR or make host
decisions about individual bodies. Rustc still prepares MIR on the GPU4 and
GPU7 entry paths and still handles library packaging. The new stage does not
extend language coverage or port LLVM.

`GPU_SSA_MASK` selects independent experiments via the direct worker or the
resident client's per-request flags. Specify a decimal integer 0 through 31.
Absence preserves the previous protocol. Zero measures the previous compiler
with counters and 31 enables every group. The previous optimizer remains
active in both. The separate `GPU_TYPED_NO_OPT=1 GPU_STACK_ONLY=1` replay
disables even the previous optimizer and allocator. Combining either legacy
switch with a mask is an error. Rustc records the policy dependency. The
source namespace includes the mask, so raw requests can have different symbol
prefixes for identical source bytes. We compare definitions after removing
only that prefix and replay the identical request with and without counters.

| Bit | Change | Counters |
| --- | --- | --- |
| 1 | Inline bounded typed leaf expressions on fallthrough calls | inlined |
| 2 | Propagate immutable scalar and aggregate fields and eliminate unused single definitions | promoted, propagated, erased |
| 4 | Thread empty latches and preheaders, use conditional fallthrough and strength-reduce multiplies | threaded, fallthrough, reduced |
| 8 | Compact frames, recycle spills and select physical scalar operands | direct, spills, frames, largest |
| 16 | Schedule high-latency operations within basic blocks | reordered |

The call epoch builds an immutable summary per typed item, with one thread per
item and no recursion. It permits a single returning expression and preceding
full-width copies in a single block of up to 16 instructions. Parameter
projections have to match ABI components. Substitution cannot grow the body
or change block numbering. Calls with observable effects, nontrivial control
flow, wide invoke descriptors or unknown targets retain their call edges.
The indexed format omits source inlining hints. In particular this experiment
can inline the body of `state::weight` despite its Rust hint. Its symbol is
retained. The matched CPU control must use the same materialization policy.

Each 128-thread block owns a function. Threads scan single-definition facts
and use counts, then project from immutable producers, then delete dead pure
definitions with barriers between phases. Only literals and stable parameter
values can replace captured fields. Multiple or partial definitions and
address escapes block promotion. This is a restricted SSA analysis without
phi construction, loop invariant load motion or alias speculation. Threading
follows up to eight empty blocks in functions with at most 1024 blocks.
Modular multiplies by powers of two can become shifts. Multipliers of the form
`1 + 2^k` can use shifted adds on allocated scalars with bits 4 and 8 together.
Scheduling swaps at most six independent scalar neighbors per operation.
Memory, checks, calls and terminators stop motion. Offsets and unwind rows
are computed after selection.

Typed allocation uses the existing CFG liveness fixed point, including
loop edges and values live across calls. It reserves staging registers for
ABI and aggregate transfers, assigns addressable locals distinct homes and
reuses equal-layout spill slots with disjoint intervals within a 32-entry
search window. Wide MIR shares the scalarization, scheduling, jump threading,
strength reduction and direct scalar emitter. Call summaries, branch
fallthrough rewriting and spill-slot reuse are typed-only. Wide MIR retains
dedicated callee-saved registers, x8 indirect results and outgoing scratch. Its threshold for promotion falls to two uses
and register-only values lose their stack homes. Unhandled instructions use
the existing device selector.

## Evidence and limits

The release harness compares pristine rustc, the matched fork with LLVM,
zero, 31 and each single-bit removal. State and Adler use the typed diagnostic
flags including MIR inlining and disabled cross-crate inlining for every
mode. Unicode uses SRC4, the lexer uses GPU7 with that same Unicode variant,
and the 16 generated Cargo dependencies use SRC2 in a four-slot service.
The five native loops execute in balanced order with one warmup and ten
measured pairs. Times cover the in-process workload only. Ratios divide
all-on elapsed time by the named control. Smaller is better. A quality gate
requires the upper 95% bound at most 1.05. Single compilation wall times are
diagnostic. Direct GPU runs include worker startup, recording, and any diagnostic
`-Zprint-mono-items` overhead. The direct controls do not capture. Models
include a clean Cargo graph and the client. Avoid comparing those scopes.

* Native rows report archive text bytes, static load/store and instruction
  counts, a disassembly estimate of peak stack allocation including saves,
  timer binary bytes and hashes. Stock emits the models in the client, leaving
  the archive text empty. Model text, stack and instruction comparisons
  therefore cover the same 8192 linked symbols in every timer. Other static
  metrics cover library members only, so the lexer runtime includes Unicode
  while its size reports just the lexer. Device frame counters exclude register saves.
  Spills count unallocated scalar or pair candidates, excluding pinned homes.
  They do not measure dynamic memory traffic.
* Compiler rows report CUDA event times, upload, publication and object
  capacity. Extra device allocations are 48 bytes of counters plus 80 bytes
  per reserved typed item when summarizing. Each transform block uses 12 KiB
  of shared facts. The service records per-request arena use and Cargo RSS.
* The state client checks exact writes, same-address swaps, two caught panics,
  caller drops and post-unwind writes. Other clients check Adler results,
  exhaustive Unicode tables, lexer rows and panic behavior and all 8192
  generated outputs. Private trap mutations confirm that selected library code
  executes. A deliberate shifted-add encoding error must fail the timed
  differential oracle.
* Nsight Systems and Compute Sanitizer replay each all-on request, using the
  first library as the representative model replay. The model service also
  checks every physical request against a receipt, archive and mode. Disabled
  groups must have zero transformations and all groups must change real code
  somewhere in the suite. Some groups have no eligible operations in a given
  workload. Their single-bit removals can legitimately produce identical code.
