---
id: TASK-007
title: Validate the integrated compiler and expand real crate coverage
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:05:00Z'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-006. Compare with just oracle --worker /absolute/path/to/worker on GX10. Pilot passed 136 cases. Extend to >10 simultaneously live scalars for spills, fold and dead-code counters, bool and u64 generic specializations, and invalid or unsupported features. Fingerprint worker.cu, all candidate *.hpp files and built worker for comparative timings. Keep the 1.35x model and 0.33s cold pilot distinct.
<!-- SECTION:NOTES:END -->
