---
id: TASK-048
title: Measure the cost of the remaining CPU compiler work and verify native quality
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - evidence
  - profiling
dependencies:
  - TASK-047
priority: high
ordinal: 49000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-f623f2c0 limits the current policy to a modeled 1.148× even if both selected units vanish. E-3030dbb9 and E-07e58f87 leave CPU timing noise and a 43.39× Adler runtime regression to explain. Build candidates/coverage-model from the pinned five graphs, service timeline and checked native clients. Preserve the frozen suite.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Map critical paths by package, crate and stage using actual Cargo epochs, profiles and physical worker events. Compute coverage needed for 2× and distinguish simulated savings from measured ones. Reject a shifted clock and a missing selection.
- [ ] #2 Separate launch, I/O and verified in-process execution for the generated models, adler2 and both lexer libraries. Recheck CPU-only args-cli clean dev and generic public edit with controlled scheduling. Keep raw paired distributions, checksum mutation results and unresolved effects in Hyp.
- [ ] #3 From the traces select and preregister the highest critical-path dependency outside the selected pair in generic or derive-json, including package ID, features and exact input boundary. Record tie-breaking, profile, host stages and measurement scope before implementation.
<!-- AC:END -->
