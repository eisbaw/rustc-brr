# GPU7 scheduling and addressing screen

Use the [paired stage 1 setup](../crate-batch/README.md#measurement)
and [frozen inputs](../../benchmarks/README.md). Run inside the project
Nix shell on each host. Rust and CUDA builds use the existing build trees.

```sh
# Source host, with new files staged
just sync pin-inputs
# GX10, under ~/topics/rust_gpu_accel
just worker batch flat performance-screen
```

For another sample on the same binaries, run
`python3 candidates/performance-screen/run.py` on GX10. Each invocation
creates a fresh `runs/performance-screen-*` directory. The script rejects a
stale worker, invalid reference, missing physical request or incorrect
program result. A byte-flipped expected ELF exercises the failure path.
Look for the specific reason in `failure` or the failed step's stderr.

## Same backend, eight variants

[screen.cu](screen.cu) takes independent GPU7 images from real clean
Cargo builds. CPU rustc has already performed parsing, semantics,
MIR construction, optimization, monomorphization, ABI and packing.
Every trial uploads the same immutable MIR from pinned pages into private
device input because optimization rewrites it. CUDA runs the existing
whole-program GPU7 simplification, SSA passes (mask 31, no call summaries
for GPU7), register allocation, AArch64 lowering, layout and ELF emission.
Only complete objects and rejection counters go back via mapped host pages.
The common device functions also back the ordinary single-request kernels.
This tests a native CUDA alternative to LLVM for supported crates. No
LLVM C++ passes or WebAssembly execute on GPU.

* **Addressing.** The indexed control uses input base plus wire offsets.
  [Device fixups](../unit-pointers/fixup.cuh) resolve the owner, instruction
  array, block map and local layouts once per function after every upload.
  Those four pointers occupy 32 bytes per item on GX10, including zeroed
  nonfunction entries. Each stage binds its own item. Other functions use
  indexed lookups. Local identifiers, symbols, field records and relocations
  retain their original encoding.
* **Serial and streams.** [The queue](../unit-pipelines/queue.cuh) submits
  complete pipelines either to one stream or one nonblocking stream per
  unit. Each unit owns its image, pieces, fragments, counters and output.
  A common start event orders the clocks. No host wait occurs between stages
  or while feeding the other units.
* **Shared grids.** [The kernels](../unit-grids/stages.cuh) run one stage
  across every unit. Padded grids use item x unit coordinates and skip
  excess blocks. Compact grids interleave valid items across units via an
  eight-byte key per item. The timed interval includes building and
  uploading these keys every trial. Both use a per-unit layout block and
  a single batch publication kernel. The stage barriers can delay small
  units until the largest finishes.

The compiler first links fresh single-worker captures and executes
`tiny`, `args-cli` and `generic`. The flat CPU compiler must return identical
bytes and receipts. Every replayed ELF must equal the corresponding
single-worker ELF byte for byte. Replays avoid repeating the linker.
`captures.json` records work sizes and `bursts.json` gives the exact order.
The three independent requests are tiny, pico_args and itertools from
separate builds. Mixed adds args_cli and generic. This deliberately makes
dependent crates ready together. Descending sorts by request bytes.
Repeated uses four copies of the mixed set, each with disjoint storage.
These are forced bursts, with no timing credit for Cargo producing them.

## Reading the results

Each burst stores CSV in `stdout` and startup and memory costs in `stderr`.
Round zero is an excluded warmup, followed by 13 shuffled rounds and a
separate overlap probe. Stdout rankings give median wall in microseconds,
schedule, pointer switch, objects per second and peak overlapping units.
The probe uses CUDA global timestamps around function lowering CTAs. Peak
counts distinct units with overlapping CTA lifetimes. It measures neither
SM utilization nor instruction issue. Timing excludes that instrumentation.

* `wall_us` runs from the first host submission through synchronization
  after the final publication. It includes resets, transfers, CUDA event
  instrumentation, fixups, kernel launches and queueing. It excludes
  initialization, file loading, validation, preallocation, descriptor setup,
  and comparison. `setup_us` includes those one-time input costs. The
  separate CUDA initialization time excludes lazy first-kernel loading.
* `first_us` and `tail_us` are CUDA event times to the earliest and latest
  publication. Shared grids have one observable completion for both.
  Stage columns sum elapsed stream intervals, including contention and
  possible host launch gaps. They overlap across streams. Submit covers
  resets and input copies. Compact key creation and upload precede that
  interval. `key_pack_us` measures host construction alone. Bind includes
  event overhead even with fixups disabled.
* Device payload bytes equal base plus pointer table, compact keys and
  trace buffers. Pinned bytes equal unit pinned bytes plus compact keys.
  All variants reserve these buffers up front. The counts omit allocator
  rounding, runtime workspaces and context memory.

## Natural Cargo

`cargo.jsonl` records two shuffled clean release builds per policy per
graph on the same eight CPUs and eight Cargo jobs. `startup.json` records
separate readiness and shutdown costs for the two persistent services.
These builds use the ordinary two-slot service and natural dependency
order. They do **not** substitute the burst scheduler above.

* Stock uses the pristine compiler. Disabled uses the fork without GPU
  dispatch. Frontend selects four rustc frontend jobs. Ranked also queues
  large HIR bodies first for eligible checks at 256 or more body owners.
  Smaller units keep normal ordering.
* LLVM uses the materialization policy for selected units. CPU runs the flat
  host implementation. GPU and GPU ranked run the same native compiler
  stages as the single-worker reference. Only GPU ranked also selects the
  four-job ranked frontend. The fork's legacy GPU5 packing switch does not
  apply to GPU7.
* Stock LLD and GPU ranked LLD request the fork's stage 0 GNU-compatible LLD
  driver. `lld.json` records the tool requested by the flags. Cargo trials
  do not trace the linker process. Compare each to its default-linker
  counterpart.
* On compiler the service processes the unicode_xid source bundle and
  rustc_lexer MIR. On generic it processes itertools and generic MIR.
  The other units, metadata, packaging and final link remain on the host.

All selected units require matching physical receipts and all builds must
run successfully. Native code, inlining and code quality can differ
from pristine LLVM. This quick screen checks outputs and records timings.
It cannot establish runtime parity, a suite-wide gain or the 2× goal.
