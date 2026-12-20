---
id: TASK-011
title: Select the next compiler design using paired GX10 evidence
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:25:00Z'
labels:
  - decision
  - gx10
dependencies:
  - TASK-008
  - TASK-009
  - TASK-010
references:
  - PRD.md
priority: high
ordinal: 11000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Compare compatible frozen revisions against the original control and each other. Decide whether to combine, expand, replace or retire each approach.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Show speed, coverage, memory, runtime quality and uncertainty for every workload. Distinguish algorithm gains from device gains.
- [ ] #2 Assess the linked hypotheses against their criteria. Explain remaining ceilings and create the next work items in Backlog with concrete tests.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-008. Hyp E-746896aa covers 12 balanced paired O3 linked trials on each supported kernel. Median LLVM/warm through-link speedups 0.94 and 1.04 with both intervals crossing unity. Warm service improves fresh GPU by over 3x, but generated code ran 7.85x and 13.53x slower than LLVM. No native suite result. TASK-015 addresses O3 quality. Distinguish CPU driver/link overhead from object latency.
<!-- SECTION:NOTES:END -->
