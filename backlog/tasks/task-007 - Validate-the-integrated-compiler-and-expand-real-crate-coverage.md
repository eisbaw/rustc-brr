---
id: TASK-007
title: Validate the integrated compiler and expand real crate coverage
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
labels:
  - correctness
  - resident-mir
dependencies:
  - TASK-005
  - TASK-006
references:
  - PRD.md
priority: high
ordinal: 7000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test the entire GPU path on GX10. Expand language and dependency support as whole programs expose gaps.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Pass the differential suite and appropriate upstream run-pass, codegen and UI cases. Compare incremental edits to clean rebuilds.
- [ ] #2 Account for every unsupported crate, CPU service and failed input. Run the fixed corpus with native output checks and retain minimized regressions in the test suite.
<!-- AC:END -->
