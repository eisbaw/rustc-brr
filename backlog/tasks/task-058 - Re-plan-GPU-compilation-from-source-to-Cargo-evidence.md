---
id: TASK-058
title: Re-plan GPU compilation from source-to-Cargo evidence
status: To Do
assignee: []
created_date: '2026-12-21T10:41:00Z'
updated_date: '2026-12-21T19:23:00Z'
labels:
  - wave4
  - whole-crate
  - replan
  - research
dependencies:
  - TASK-057
priority: high
ordinal: 59000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Write no implementation. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Select the next compiler boundary and workload from observed critical paths, quality and remaining coverage. Plan only one additional wave while the project remains experimental.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Update TESTING.md and assess the registered hypotheses using linked evidence. Create reviewed dependency-ordered Backlog tasks with explicit test oracles, a user journey and end hardening. End the next wave with another self-describing re-plan task unless scope is firm. Keep execution separate.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
New user steering during TASK-055.02. Full port of all rustc from CPU to GPU, no individual function offloads. Include results of TASK-059, update PRD.md and RESEARCH.md for this product target. Whole compiler parity, actual pinned compiler execution, no host semantic queries, device-parallel scheduling and 2× remain the goals. Plan from concrete remaining gaps.

User direction supersedes earlier plans. No further work on interpretation. The only active Wasm route is a native JIT for whole rustc. Include TASK-062 outcomes and E-5b056ec5 on the direct source test, which showed 16.47× vs pristine materialized rustc and 1.108× vs the same compiler on CPU. Keep the two attribution questions separate.
<!-- SECTION:NOTES:END -->
