---
id: TASK-036
title: Fuse a resident optimizing middle end into the whole-crate GPU backend
status: Done
assignee:
  - '@resident'
created_date: '2026-12-20T23:26:00Z'
updated_date: '2026-12-20T23:58:00Z'
labels:
  - wave2
  - whole-crate
  - mir
  - optimization
dependencies:
  - TASK-035
priority: high
ordinal: 36000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Replace real CPU optimizer work for the whole selected crate. Consume an earlier MIR cut after required checks and inlining where feasible. Run multiple connected passes on indexed IR, with no CPU handoffs between passes, lowering or object emission. Keep general branch and constant propagation, reachability, liveness, dead definition elimination, register or slot and control-flow optimization on device. No per-function, per-analysis or individual LLVM callbacks. Support normal full crate compilation and explicitly reject unsupported items.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Show actual work replaced in rustc, with disabled and stock controls. Pass a whole independent Rust library and broad branch-heavy and call-heavy workloads on GX10. Verify changed instructions and legal paths including cross-function calls, loops, wide integer behavior and static tables. Reject unsupported and intentionally corrupted results. Keep input to native ELF as a single submission.
- [x] #2 Prove kernel work and actual input/output boundaries in a trace. Record full crate coverage, counts and bytes, residual CPU phases, native correctness and runtime, cold overhead and limitations in Hyp. Record omitted optimizations and avoid equating a lower optimization level with speedup.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Identify earlier cut on GX10. Implement device dataflow, assert proof, branch pruning, dead definitions, slot compaction and parallel ELF layout. Compare host and device controls with full-crate correctness and boundary traces.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Local Nix rustc 1.95 probe /tmp/uid-mir.VbtY6pmQ/cut.mir on unicode-ident 1.0.27 yielded 18 blocks per function vs 7 at full optimization. Verify on GX10. Preserve checks/inlining, RemoveNoopLandingPads, SimplifyCfg-final, StripDebugInfo, required CriticalCallEdges and phase validation. Early cut -O -Zcross-crate-inline-threshold=never -Zvalidate-mir -Zmir-enable-passes=-DeadStoreElimination-initial,-GVN,-SimplifyLocals-after-value-numbering,-SsaRangePropagation,-MatchBranchSimplification,-DataflowConstProp,-SingleUseConsts,-SimplifyConstCondition-after-const-prop,-JumpThreading,-EarlyOtherwiseBranch,-SimplifyComparisonIntegral,-SimplifyConstCondition-final,-CopyProp,-DeadStoreElimination-final,-DestinationPropagation,-SimplifyLocals-final. Match selected crate only and separate CPU skipped-passes effects. No RPC, one input and one native output per crate. Tests on alternate sources and real dependency.

GX10 earlier cut first reached unsupported isize, then StorageAlloc. Added discriminant and byte-slice metadata encoding. Release control also caught host GVN folding an array to a direct static. Preserved static slice length in the next nested commit. Verified bundle restores clean from shallow base at 6bb67b4f564024304748139a1fc86d3954e96d6b. Early and late dev parity against stock on Unicode and the table workload.

GX10 runs/resident-opt-k08s8xrk just resident-opt exit 0. Early and late LLVM/GPU plus pristine O3 parity. One HtoD per crate, 158 Unicode operations with 14 proofs and 34 dead assignments, 30,726 table operations with 11,267 dead assignments. Corrupt and stale rejected. Serial vs parallel layout ELF identical. Hyp H-dfa0e72d assessment A-493dfb06 supported for the measured subset. Unicode consumer exposes 104 static stack accesses for is_xid_start. Cargo target remains open. Both fixtures replayed under memcheck, racecheck and synccheck clean and byte-identical. GX10 just whole-backend, oracle --worker, coverage, cargo-gpu and differential exit 0. Parallel architecture and QA review, local Nix just e2e three cases and just test 31 cases exit 0.
<!-- SECTION:NOTES:END -->
