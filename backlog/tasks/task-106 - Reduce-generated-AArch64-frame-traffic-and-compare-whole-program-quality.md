---
id: TASK-106
title: Reduce generated AArch64 frame traffic and compare whole-program quality
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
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
- [ ] #1 Execute the original and changed iterator and first_token cases with matched CPU and CUDA algorithms. Verify semantic checks and execution ownership after optimization.
- [ ] #2 Measure compile cost, spill and frame traffic, instruction count, native size and linked runtime against the unoptimized candidate and pristine on GX10. Report the 1.05 threshold and any quality cost explicitly.
<!-- AC:END -->
