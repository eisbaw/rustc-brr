---
id: TASK-055.02
title: Port the highest-cost additional dependency selected from frozen traces
status: To Do
assignee: []
created_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - coverage
dependencies:
  - TASK-052
  - TASK-053
parent_task_id: TASK-055
priority: high
ordinal: 61000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use the TASK-048 preregistered dependency from generic or derive-json. Cover the complete collected crate under its locked version, features and original Cargo profile. Specify whether the compiler consumes source, expanded input or indexed MIR. Include build scripts and proc macros in the wall clock.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify every selected native definition and caller-owned specialization against an independent pinned inventory. Confirm a consumer reaches GPU-produced code and compare frozen and additional valid and invalid inputs with pristine.
- [ ] #2 A missing dispatch, changed feature set or CPU-generated copy of a selected item must fail. Report host stages, dependency releases, quality and measured GX10 costs in Hyp.
<!-- AC:END -->
