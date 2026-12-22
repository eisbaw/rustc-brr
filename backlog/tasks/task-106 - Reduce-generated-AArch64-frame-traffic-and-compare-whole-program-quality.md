---
id: TASK-106
title: Reduce generated AArch64 frame traffic and compare whole-program quality
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:18:00Z'
labels:
  - research
  - wave9
  - codegen
  - performance
dependencies:
  - TASK-102
priority: high
ordinal: 109000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-quality use measured code hot spots to implement device-side value placement and optimization across the emitted graph. Preserve independent CPU lowering as a control. Target the observed order-of-magnitude runtime regression.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Execute the original and changed iterator and first_token cases with matched CPU and CUDA algorithms. Verify semantic checks and execution ownership after optimization.
- [x] #2 Measure compile cost, spill and frame traffic, instruction count, native size and linked runtime against the unoptimized candidate and pristine on GX10. Report the 1.05 threshold and any quality cost explicitly.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-d1e3c7c9. Use E-9ece6e4e archived QEMU harness to count dynamic guest SP operations. Implement device-side optimization after selection, then measure stock, old and new builds and runtime in the same workload.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If the iterator blocks, use TASK-099 first_token for independent preliminary measurements by recording the blocker and changing the dependency through the CLI. Keep iterator acceptance open.

E-7589e66b sampled PC evidence. 4552 of 7964 gpu_ instructions access SP. Focus on stack forwarding, compaction, live-range reuse and cross-fragment value placement. Measure task 102 controls.

H-d1e3c7c9 supported by E-9ece6e4e and E-4274878b. just iterator-quality. Original and changed same matched CPU/CUDA objects, real linked paths, six traps, loan and bound diagnostics, edit/revert/break/repair. Nsight traces include optimize, no intermediate transfers. Independent guest replay in E-4274878b traffic folder. Paired Cargo runtime ratios to old 0.386/0.374/0.381. Stock ratio median 1.865 misses 1.05. Warm compilation 1.273→1.449 ms CUDA. Limited direct SP transfers and selector-specific convention. No stack op attribution to allocator spills alone.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added opt-in GPU value forwarding, dead stores elimination and branch layout for the 29-body iterator. Dynamic direct frame accesses 14311→3723, guest instructions 25673→13261. ELF 33648→17048 bytes. GX10 linked program 9.19→3.50 ms vs 1.86 stock. Clean build steady 315 ms vs previous GPU 286, matched CPU 319 and stock 348. First optimized build 568 ms. Separate quality and end-to-end gates missed.
<!-- SECTION:FINAL_SUMMARY:END -->
