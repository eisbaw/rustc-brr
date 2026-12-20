---
id: TASK-036
title: Fuse a resident optimizing middle end into the whole-crate GPU backend
status: To Do
assignee: []
created_date: '2026-12-20T23:26:00Z'
updated_date: '2026-12-20T23:27:00Z'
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
- [ ] #1 Show actual work replaced in rustc, with disabled and stock controls. Pass a whole independent Rust library and broad branch-heavy and call-heavy workloads on GX10. Verify changed instructions and legal paths including cross-function calls, loops, wide integer behavior and static tables. Reject unsupported and intentionally corrupted results. Keep input to native ELF as a single submission.
- [ ] #2 Prove kernel work and actual input/output boundaries in a trace. Record full crate coverage, counts and bytes, residual CPU phases, native correctness and runtime, cold overhead and limitations in Hyp. Record omitted optimizations and avoid equating a lower optimization level with speedup.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Local Nix rustc 1.95 probe /tmp/uid-mir.VbtY6pmQ/cut.mir on unicode-ident 1.0.27 yielded 18 blocks per function vs 7 at full optimization. Verify on GX10. Preserve checks/inlining, RemoveNoopLandingPads, SimplifyCfg-final, StripDebugInfo, required CriticalCallEdges and phase validation. Early cut -O -Zcross-crate-inline-threshold=never -Zvalidate-mir -Zmir-enable-passes=-DeadStoreElimination-initial,-GVN,-SimplifyLocals-after-value-numbering,-SsaRangePropagation,-MatchBranchSimplification,-DataflowConstProp,-SingleUseConsts,-SimplifyConstCondition-after-const-prop,-JumpThreading,-EarlyOtherwiseBranch,-SimplifyComparisonIntegral,-SimplifyConstCondition-final,-CopyProp,-DeadStoreElimination-final,-DestinationPropagation,-SimplifyLocals-final. Match selected crate only and separate CPU skipped-passes effects. No RPC, one input and one native output per crate. Tests on alternate sources and real dependency.
<!-- SECTION:NOTES:END -->
