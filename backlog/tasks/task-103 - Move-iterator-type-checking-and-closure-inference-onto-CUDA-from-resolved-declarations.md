---
id: TASK-103
title: >-
  Move iterator type checking and closure inference onto CUDA from resolved
  declarations
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T02:47:00Z'
labels:
  - research
  - wave9
  - native
  - inference
dependencies:
  - TASK-101
priority: high
ordinal: 106000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-infer extend the earlier QIN4 candidate to the real iterator including its full token graph, matching the typed controls without local answers. Keep independent owner work parallel. Maintain the query guard and compare against pinned upstream behavior.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Require original and edited graph execution, type and method facts, closure capture and loan checks against typed and pristine controls. Reject injected host inference and an invalid source at the right location. Reject unsupported full library attempts explicitly.
- [ ] #2 Time a single resident submission through usable code on GX10 and the same CPU implementation. Include preparation, startup, bytes and any regression. Record the first unsupported family for TASK-067.
- [ ] #3 First inventory and supply the FromFn, FnMut, opaque bounds and Index<RangeFrom<usize>> declaration facts. Independently validate the move and mutable closure state. Reject a missing impl or changed bound without importing local answers.
<!-- AC:END -->
