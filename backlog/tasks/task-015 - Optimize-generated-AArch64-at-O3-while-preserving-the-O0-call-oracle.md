---
id: TASK-015
title: Optimize generated AArch64 at O3 while preserving the O0 call oracle
status: To Do
assignee: []
created_date: '2026-12-20T19:24:00Z'
updated_date: '2026-12-20T19:48:00Z'
labels:
  - resident-mir
  - performance
  - quality
dependencies:
  - TASK-008
priority: high
ordinal: 15000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Linked GX10 -Copt-level=3 pilot and tree in runs/linked-dz6yu7jr expose a generated-code regression. GPU bodies retain 2 and 15 CALL26 edges respectively versus zero with LLVM. The corresponding object text sizes from size are 416 vs 76 bytes and 2492 vs 124 bytes. LLVM uses CSEL in both, 9 and 21 instructions in exported bodies respectively. Test the contribution of inlining, branch simplification and frame traffic with isolated paired trials. Keep the unoptimized object oracle intact.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Transmit the optimization level explicitly. Apply bounded inlining, control-flow simplification and redundant move/frame elimination to supported optimized kernels. Retain the O0 two-call oracle.
- [ ] #2 Prove native parity, spills, overflow and rejection behavior. Compare paired optimized runtime, symbol text and build latency against original GPU and LLVM including link cost.
- [ ] #3 Record evidence in Hyp and account for remaining regressions against the PRD runtime quality target.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GPU2 at 14ce6683c uses wire word 3 for the leading export count. When adding optimization flags, version the request and keep the count. Code scratch is bounded by the maximum instruction count. Any pass expanding IR must size scratch and live sets for the transformed bodies, preserve per-instance isolation and reject overflow before writing.

Forward-carried from TASK-016. E-5d747e0d shows --jobs-frontend=8 with -Zunstable-options reduced linked latency on 4096 O0 exports by 27–35% across LLVM, CPU8 and warm GPU. Match frontend jobs for every compiler, budget for Cargo concurrency, preserve metadata costs and baseline defaults. Reuse identical worker binaries across comparisons. Full self-profiling distorts parallel timings severely. Keep those runs out of latency samples.
<!-- SECTION:NOTES:END -->
