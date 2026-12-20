---
id: TASK-015
title: Optimize generated AArch64 at O3 while preserving the O0 call oracle
status: Done
assignee:
  - '@optimize'
created_date: '2026-12-20T19:24:00Z'
updated_date: '2026-12-20T19:56:00Z'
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
- [x] #1 Transmit the optimization level explicitly. Apply bounded inlining, control-flow simplification and redundant move/frame elimination to supported optimized kernels. Retain the O0 two-call oracle.
- [x] #2 Prove native parity, spills, overflow and rejection behavior. Compare paired optimized runtime, symbol text and build latency against original GPU and LLVM including link cost.
- [x] #3 Record evidence in Hyp and account for remaining regressions against the PRD runtime quality target.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Version the packet to GPU3. Keep the old selector for O0 and for optimization budget overflow. Symbolically inline pure helpers and optimize native leaves on device. Pair old and optimized GPU modes against LLVM with linked caller and runtime checks on GX10. Record limitations and evidence in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GPU2 at 14ce6683c uses wire word 3 for the leading export count. When adding optimization flags, version the request and keep the count. Code scratch is bounded by the maximum instruction count. Any pass expanding IR must size scratch and live sets for the transformed bodies, preserve per-instance isolation and reject overflow before writing.

Forward-carried from TASK-016. E-5d747e0d shows --jobs-frontend=8 with -Zunstable-options reduced linked latency on 4096 O0 exports by 27–35% across LLVM, CPU8 and warm GPU. Match frontend jobs for every compiler, budget for Cargo concurrency, preserve metadata costs and baseline defaults. Reuse identical worker binaries across comparisons. Full self-profiling distorts parallel timings severely. Keep those runs out of latency samples.

GPU3 commit 44461bb14. Hyp E-17a21e3b preserves paired LLVM vs original vs optimized builds, timing spread, bootstrap commands, native checks and secondary pinned results. Tree now 7 instructions and pilot 8, both frameless with no calls. O0 two-call oracle and 4096-export scale match the original selector. Pilot misses the primary unpinned runtime gate, despite passing CPU4 and CPU9 replays independently. No default recommendation. For subsequent timings on GX10 report core capacity and pin each native comparison within a CPU class. Keep unpinned end-user trials separate. TASK-019 continues differential coverage and TASK-020 strengthens candidate verification.
<!-- SECTION:NOTES:END -->
