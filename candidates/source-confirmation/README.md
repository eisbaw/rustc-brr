# Native Cargo confirmation on GX10

Run in the project Nix shell after [preparing the stage 1 pair](../crate-batch/README.md#measurement),
[frozen inputs](../../benchmarks/README.md) and [measureme tools](../../docs/gpu-experiments.md#performance-control).
Use an idle machine with no other experiment running.

```sh
# Source host, after staging new files
just sync pin-inputs
# GX10, under ~/topics/rust_gpu_accel
just worker batch flat whole-worker source-flat-worker
just source-confirmation
```

The recipe accepts individual phases `profiles`, `developer` and `release`.
Each creates a fresh directory under `runs/source-confirmation-*`, verifies
the paired compilers, restores a new checkout from upstream and the git
bundle, and checks its contents against the pinned fork. User builds use
the existing verified release compiler cache. Bootstrap is separate.
Look for `finished.json` before using results. A failed trial stops the
phase and retains the command, logs and exception. Check the per-phase
identity and policy records before comparing runs.

## What runs where

[Hyp](../../hyp) H-a17fe940 fixes one release policy for both worker lifetimes.
The native CUDA service uses two independent slots and all five optimizer
groups (mask 31). No Wasm compiler participates. The [flat CPU schedule](../source-flat-cpu/README.md)
uses the same algorithms and driver. Both must match in physical input
fingerprints, receipts, native object fingerprints, selected archive member
hashes, transformation counter multisets and linked executable bytes.

| Cargo package | Direct source on device | Whole optimized MIR to device ELF | CPU-only Rust units |
| --- | --- | --- | --- |
| [tiny](../source-programs/README.md) | bench_input scalar interface | tiny | none |
| [args-cli](../source-args/README.md) | bench_input scalar interface | pico_args, args_cli | none |
| [generic](../source-itertools/README.md) | none | itertools, generic | bench_input, either |
| [compiler](../source-cargo/README.md) | unicode_xid library with slice template | rustc_lexer | bench_input, compiler |
| derive-json | none | none | entire disabled fork graph |

The scalar interface produces no ELF. CPU rustc still checks declarations,
writes metadata, packages archives and invokes the linker. The optimized
MIR path leaves macro expansion, semantics, MIR construction, optimization,
monomorphization, ABI, layout and packing on CPU. The mixed configuration
does not establish general GPU-only compilation. The separate
[restricted source-to-object result](../whole-batch/README.md) never enters
these ratios.

Each release phase includes rejected selected dev builds, direct captures,
independent LLVM inventories and native probes for the program units, and
separate Nsight and host profiles. Inspect each package's `verified.json`.
Inventory-only LLVM builds disable optimizer passes and LLVM inlining
to retain symbols. In ordinary builds the optimizer can discard some
of those symbols. The ordinary check records surviving linked definitions
and requires materialized LLVM program and public library witnesses.
Fresh Cargo stderr can replay earlier messages. The runner matches physical
service records only for dirty selected units and checks the complete
service logs after shutdown. The no-op and both frozen edits use primed
release targets, with independent clean rebuilds and a pristine control.
The worker receipt uses a local fingerprint for accidental mismatches.
It assumes a trusted compiler. Each optimizer row must match the request
fingerprint and physical nonce. The linked GPU7 instruction audit verifies
unmodified bytes and resolved call, address and local-exec TLS patches
in `.text`. It masks `.data.rel.ro` relocation slots when matching
constant bytes. Those data pointers remain outside the audit.

## Measurement

Every process inherits the same eight CPU cores. Cargo gets eight jobs.
In each phase, each package gets an excluded warmup followed by ten
randomized order-balanced blocks. The baseline uses pristine rustc.
Other controls use the disabled fork, materialized LLVM and the flat
schedule where selected. Cold timing includes service creation through
shutdown. Warm timing measures Cargo through exit, with startup recorded
separately. Each release build has an empty target, even on a persistent
service. The CPU-only graph is measured independently for both lifetimes.
The developer phase compares only pristine and disabled dev with the
[frozen scenarios](../../benchmarks/README.md).

[Paired bootstrap](../../tools/confirmation_report.py) uses 10,000 resamples
within packages. The suite takes the geometric mean of the five paired
medians. Check the 95% lower bound against 2× and each program's upper
runtime ratio bound against 1.05. Runtime includes process launch and
output checks over eleven repetitions after warmup. Peak RSS is a
single-process maximum. Service statistics record independent memory
reservations. Timing samples exclude artifact inspection, correctness
checks, traces and bootstrapping.

## What the five builds measured

GX10 run `source-confirmation-release-w2vl_cr8` falsified H-a17fe940.
Against pristine rustc, cold was **0.655×** (95% interval 0.650–0.664)
and persistent was **1.078×** (1.072–1.091). Neither reached 2×.
All five runtime upper bounds exceeded 1.05 in both suites, including
the noisy CPU-only control. Generic's persistent executable took
12.856 ms versus 0.760 ms pristine, a paired 17.00× slowdown.
Keep this policy experimental.

| Package | Pristine / cold | Pristine / warm | Flat CPU / warm | Kernel union in separate trace | Clean GPU submissions |
| --- | ---: | ---: | ---: | ---: | --- |
| tiny | 0.377× | 1.004× | 0.988× | 0.410 ms (0.27%) | 1 interface, 1 object |
| args-cli | 0.535× | 1.110× | 0.995× | 1.520 ms (0.76%) | 1 interface, 2 objects |
| generic | 0.950× | 1.025× | 0.996× | 1.231 ms (0.14%) | 2 objects |
| compiler | 0.640× | 1.308× | 0.974× | 11.367 ms (4.54%) | 2 objects |
| derive-json | 0.987× | 0.975× | — | — | none |

No traced build had simultaneous kernels in different slots. Kernel
union measures the fraction of profiled Cargo time with a kernel active.
It cannot measure SM occupancy. Startup cost 194–199 ms per persistent
service. Cold shutdown alone took 103 ms at the median. No matched
flat comparison established a GPU-specific win. The repeated 302,932 KiB
wait4 peaks across selected configurations may include an inherited
high-water mark, so do not interpret these as additional worker memory.

See Hyp E-66008582 for release intervals, E-abdab29a for CPU dev and
E-4c22c8d9 for raw release samples, diagnostics and ordinary symbols.
In this first run the ordinary check was added after the timed matrix.
Independent rebuilds matched all 198 pristine, disabled and materialized
LLVM executable digests for tiny, args-cli and generic. Their ordinary
archive observations cover those rebuilds only. Future runs inspect
ordinary symbols before discarding each temporary target.

## Reading the native profile

[Segmentation](segmentation.py) uses Cargo UTC, compiler PIDs and crox,
with [the same overlap rules](../coverage-model/README.md) and stage labels
as the earlier diagnosis. Inspect the per-unit partitions, named query
counts, interval unions and the per-workload schedule replays in the
phase's `results.json`. The intermediate package `timeline.json` retains
the original coverage model's lexer-pair selection. `overlap_us` separates
named LLVM wall time across all traced PIDs from named rustc work,
including time when both are active. Cargo compiler start and duration
times are rounded to 10 ms, limiting the precision of small overlaps. The
`llvm` removal covers module optimization, LTO and object generation.
`backend` adds monomorphization, optimized MIR and lowering.
`semantic` groups frontend, borrow checking, MIR preparation and
construction, residual checks and metadata. The named type and trait
groups are examples with explicit label sets. Nested groups can overlap.
Never add their individual savings. Replay preserves dependency releases
and observed ordering between disjoint units. Simultaneous Cargo compiler
units measure potential work, without proving simultaneous queries or
CUDA occupancy. Unclassified gaps, linker and build scripts remain charged
when removing compiler phases.

On GX10 in `source-confirmation-profiles-oudo72h6`, eliminating the
LLVM intervals gave a modeled 1.164× on the frozen suite. Eliminating
the broader backend gave 1.348×. Removing semantic work and the broader
backend jointly gave 2.755×. This is a fixed-schedule model with zero
replacement cost and profiling overhead.

* For itertools, LLVM occupied 13.1 ms of an 870 ms unit. Among the
  overlapping query unions, 1,031 [borrow checks](../resident-mir/rust/compiler/rustc_borrowck/src/lib.rs#L117)
  took 193.7 ms and 1,033 [type checks](../resident-mir/rust/compiler/rustc_hir_typeck/src/lib.rs#L88)
  took 171.2 ms. Investigate batches of independent bodies across those
  queries and [MIR construction](../resident-mir/rust/compiler/rustc_mir_transform/src/lib.rs#L427)
  before serializing complete crate data. Only 20 ms of this graph had
  more than one compiler unit active.
* In derive-json, serde, syn and serde_derive offered individual zero-cost
  unit savings of 420, 340 and 340 ms. Their costs overlap, with 1.69 s
  at two active compilation units alone. Inspect the [metadata encoder](../resident-mir/rust/compiler/rustc_metadata/src/rmeta/encoder.rs#L2687)
  and nested [mono collection](../resident-mir/rust/compiler/rustc_monomorphize/src/partitioning.rs#L1156).
  Syn alone spent 169.6 ms in the metadata bucket. A target-wide queue
  should preserve Cargo's early metadata releases.
* The lexer is a different case. LLVM occupied 87.5 ms of its 180 ms unit.
  Check the [LLVM adapter](../resident-mir/rust/compiler/rustc_codegen_llvm/src/back/write.rs#L864)
  separately from [optimized MIR](../resident-mir/rust/compiler/rustc_mir_transform/src/lib.rs#L827).
  For tiny, final linking alone consumed 37.3 ms of its 90 ms executable unit.

A second GX10 run `source-confirmation-profiles-7cnd5lp5` (Hyp E-c230042b)
measured LLVM active for 60 ms of generic's 1,454 ms Cargo wall and
734 ms of derive-json's 3,521 ms. On derive-json, 583 ms overlapped
named rustc work. Removing LLVM across that schedule saved a modeled
385 ms. Suite models were 1.152× for LLVM, 1.324× for the broader
backend and 2.839× for combined semantic and backend work. Even the
combined cut confined to selected units yielded only 1.758×. In
serde_core alone, 2,289 borrow checks occupied 329 ms and 2,499
type checks 321 ms, compared with 15 ms in LLVM. These inclusive
durations overlap. Investigate batching across bodies as well as
independent Cargo units, keeping query dependencies intact.
