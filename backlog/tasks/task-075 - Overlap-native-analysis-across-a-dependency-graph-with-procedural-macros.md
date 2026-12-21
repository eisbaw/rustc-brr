---
id: TASK-075
title: Overlap native analysis across a dependency graph with procedural macros
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T23:33:00Z'
labels:
  - wave5
  - research
  - parallel
  - cargo
  - deferred
dependencies:
  - TASK-074
priority: high
ordinal: 78000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-graph. Expand beyond the previous selection into derive-json with real serde_core and syn. Respect host-target distinctions. Name every remaining host proc-macro and build-script action. Never claim these as GPU work.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile and run the locked program and compare one edited dependency against pristine. Record actual native ownership per unit, version and target. Require failure if a selected unit silently falls back.
- [ ] #2 Compare one context against serialized and matched CPU schedules. Preserve metadata release and Cargo dependency order. Show ready queue widths and actual simultaneous progress across units and bodies. Recompute the critical path with all costs.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If Cargo dependency edges prevent concurrent work, report zero overlap and the blocking edges as the result. Do not fabricate simultaneous submissions. Require both serde_core and syn on the native selection list and real receipts for each.

Deferred through TASK-073 under the explicit TASK-069 and TASK-078 correctness branch. E-0dbf5144 neither pre-MIR policy produced a usable lexer. Resume only after the native library prerequisite succeeds.
<!-- SECTION:NOTES:END -->
