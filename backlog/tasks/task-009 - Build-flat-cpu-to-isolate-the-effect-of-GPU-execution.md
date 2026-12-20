---
id: TASK-009
title: Build flat-cpu to isolate the effect of GPU execution
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
labels:
  - alternate
  - flat-cpu
dependencies:
  - TASK-004
references:
  - PRD.md
priority: medium
ordinal: 9000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test Hyp X-7f3d07e9 in candidates/flat-cpu. Use the same transformations and layout on multicore CPU, with an independent scheduler. Coordinate fixture definitions with the primary port.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Match semantics and quality, prove output against the same oracle and record worker scaling.
- [ ] #2 Compare both conversion-inclusive and execution-only costs. Retain the faster CPU baseline when evaluating hardware gains.
<!-- AC:END -->
