# A CPU control for the resident source compiler

Run `just source-flat-cpu` on GX10 from the repository Nix shell after
[preparing both release compilers](../crate-batch/README.md) and fetching
the [frozen inputs](../../benchmarks/README.md). Stage new files before
local `just sync pin-inputs`. Rebuild `just worker batch flat` on GX10 after
changing native sources. Keep the machine free of other project builds.
[Hyp](../../hyp) H-7a95b707 tracks this experiment.

The [host schedule](worker.cpp) compiles the actual device pass headers
with g++. Its inputs are SRC1–4 source frames, GPU4 typed MIR, GPU6
instance templates (using the same discovery and specialization kernels) and GPU7
wide MIR. The optional CPU executable is `runs/source-flat`. The usual
GPU service stays the default. Neither service falls back to the other.
The fork's driver, socket client, framing, nonce log, metadata and
archiving are shared. Some messages in the common transport and driver
use the historical GPU prefix even for the CPU control. Distinguish the
schedules by the verified server binary, worker log and service identity.

## Execution

* A CPU slot owns the entire request and all scratch, including one
  [logical execution lane](lane.hpp). Blocks execute sequentially within
  that slot. Barriers and atomic updates rely on this invariant. Separate
  crates share no writable compiler data. The slot threads provide host
  parallelism across submitted crates. Do not parallelize the block loop
  without changing its synchronization.
* The host uses a stable scalar prefix scan for token compaction and
  the serial branch of the shared ELF layout pass. It runs the same
  parser, template specialization, typed lowering, optimization, register
  allocation, selection and writer. Native instructions, relocations,
  unwind data and embedded interface rows must match exactly.
* Host slots reserve the same 16 or 640 MiB virtual scratch budgets.
  Pages are touched on demand. A direct CPU process reserves a 2 GiB
  virtual arena. The CPU worker operates on ordinary host buffers and
  has no CUDA launch, staging transfer or mapped publication. Resource
  limits and physical memory traffic can differ across schedules.
* To select a resident CPU control in a harness, pass
  `executable=FLAT` from [compare_flat.py](compare_flat.py) to
  [Service](../whole-batch/resident.py). Use the same verified client,
  service environment, live executable identity check before target
  reuse, pass mask and Cargo flags as the GPU. Use a fresh target
  for each independent timing.

## Comparison

The runner restricts the whole process tree to eight performance cores
on GX10, with eight Cargo jobs. Both schedules use two slots on the
frozen compiler graph and four on the independent 16-library graph.
The measured configuration uses all five optimization groups. Each
cold and persistent run uses one excluded warmup and ten randomized
order-balanced blocks with pristine rustc, the matched fork with LLVM
materialization, the CPU compiler and the GPU compiler. Cold service
time starts before launch and includes shutdown. Persistent timing
uses Cargo launch through exit after a separate worker startup.
All timed cases use fresh workspace copies and empty targets. Native checks
and compiler diagnostics are outside the measured builds.

[The Cargo checks](../source-cargo/README.md) verify physical requests,
archive members, active raw inputs and ordinary Rust consumers. Both
schedules must agree on request fingerprints, complete object hashes,
transformation counts bound to each physical nonce and input fingerprint,
and linked binary hashes.
The full optimizer uses mask 31. Mask 0 parity is a separate correctness
gate with no timing claim. A missing register pass on the same
frame must break parity. Direct replays compare the entire response
including the receipt. The CPU driver also exercises no-op, leaf,
public, private, broken and repaired edits with the older default pass
policy against clean builds and pristine rustc. Edit results support
correctness checks only.

Only compare hardware execution for inputs that pass this equivalence
check. Timings against stock or matched LLVM include compiler policy
differences. Identical generated binaries share quality limitations
described in the [optimizer experiment](../device-ssa/README.md).
The 16-library workload is a diagnostic outside the five-package goal.
