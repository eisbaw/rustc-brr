---
id: TASK-025
title: Schedule parallel GPU compilation across functions within one crate
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T22:37:00Z'
labels:
  - wave2
  - gpu
  - intra-unit
dependencies:
  - TASK-023
priority: high
ordinal: 25000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/unit-parallel. Implement a distinct selectable CUDA scheduling strategy across functions within a translation unit, e.g. warp teams for small bodies and larger blocks for expensive ones. Compare to the current single block per function. Keep results wired through the compiler.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify byte-identical objects and native results on heterogeneous small, large and skewed functions and actual mixed Cargo inputs. Check tails, scratch limits and order independence.
- [x] #2 Measure grid/occupancy or active work, distributions, kernel and full compile time on GX10. Keep controls, evidence and decision in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Add an opt-in two-warp scheduler and instrument occupancy plus kernel time. Validate serial, block and warp parity on skewed, boundary and real Cargo graphs. Record GX10 costs and evidence in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Design advice from architecture review: a 64-op compact Body covers the 43-instruction scale fixture. Two warps per block, two PCs per lane, all old live sets read before either write, full-mask warp sync and any vote. Preserve graph order and instance scratch offsets. Complementary large and small kernels on the same stream for mixed requests, skip heavy kernel if cap.ops permits. Check lengths 31/32/33/63/64/65 and odd counts, optimizer fallback, spills and branches across halves. Compose with TASK-026 and TASK-027.

Before the change the warp dispatch proof failed on GX10. Explicit GPU_UNIT_SCHEDULE selection now covers worker, batchd and flat-events. Just unit-parallel passed native parity on odd tails and max ops, skewed orders, unequal slots, actual dependency rlibs and the large fixture. GX10 runs/unit-parallel-hgk13ox5 and runs/differential-ywy8lbe3 include raw results. Warp mode passed 160 generated programs and 11360 vectors, spills, optimizer fallback and detected a mutation. Oracle, coverage and cargo-gpu passed. QA E2E 3/3, tests 19/19 and architecture review GO. TASK-026 can reuse the probe for intermediate facts, TASK-029 for sanitizers.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Hyp H-d368eca8 supported only for resident wide requests, 14.4% less device pipeline time. Skewed requests slowed down. Ten balanced registry Cargo pairs yielded block/warp 0.998 [0.952,1.021]. Keep block as integrated default.
<!-- SECTION:FINAL_SUMMARY:END -->
