---
id: TASK-045
title: Measure clean Cargo builds and native quality with the whole-stage compiler
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - journey
  - profiling
dependencies:
  - TASK-043
priority: high
ordinal: 45000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/whole-confirmation and freeze the supported policy before sampling. The earlier TASK-028 timings at 4b0cdece6 exercised a single function. Establish new measurements on the frozen five-package suite with complete selected libraries. Keep the early HIR experiment separate wherever source or settings differ.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify every selected object and linked output. Include all packages, unselected CPU-only work, disabled-fork controls and workers. A deliberately broken dispatch must invalidate a sample. Report unsupported scenarios rather than changing inputs.
- [ ] #2 Apply TESTING.md for at least ten balanced pairs, package and suite intervals, runtime quality, memory, sizes and edit checks. Separate cold and warm runs. Record raw evidence against preregistered predictions in Hyp even on failure.
- [ ] #3 Require both TASK-042 dependencies in the timed compiler case. Keep CPU inline policy matched and include disabled fork, pristine and matched LLVM controls. If a flat typed reference is missing, forbid attributing the result solely to GPU execution. Include worker startup and shutdown even outside Cargo. Show the speedup contribution and modeled ceiling from selected units separately. Four CPU graphs at parity require 32× on the fifth to reach 2× overall. Retain every rejection.
<!-- AC:END -->
