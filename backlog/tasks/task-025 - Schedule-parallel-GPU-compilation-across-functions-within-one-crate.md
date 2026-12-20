---
id: TASK-025
title: Schedule parallel GPU compilation across functions within one crate
status: To Do
assignee: []
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T22:25:00Z'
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
- [ ] #1 Verify byte-identical objects and native results on heterogeneous small, large and skewed functions and actual mixed Cargo inputs. Check tails, scratch limits and order independence.
- [ ] #2 Measure grid/occupancy or active work, distributions, kernel and full compile time on GX10. Keep controls, evidence and decision in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Design advice from architecture review: a 64-op compact Body covers the 43-instruction scale fixture. Two warps per block, two PCs per lane, all old live sets read before either write, full-mask warp sync and any vote. Preserve graph order and instance scratch offsets. Complementary large and small kernels on the same stream for mixed requests, skip heavy kernel if cap.ops permits. Check lengths 31/32/33/63/64/65 and odd counts, optimizer fallback, spills and branches across halves. Compose with TASK-026 and TASK-027.
<!-- SECTION:NOTES:END -->
