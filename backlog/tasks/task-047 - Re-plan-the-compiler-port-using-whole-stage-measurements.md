---
id: TASK-047
title: Re-plan the compiler port using whole-stage measurements
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T09:44:00Z'
labels:
  - wave3
  - whole-crate
  - planning
  - research
dependencies:
  - TASK-046
priority: high
ordinal: 47000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Re-plan task. Write no feature code. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Decide the next boundary from observed critical paths and code quality. This experiment warrants one wave at a time.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Update TESTING.md, review measured viability in Hyp and create testable dependency-ordered tasks in Backlog with a user journey and end-of-wave hardening. Finish with a self-describing re-plan task unless the scope has become firm. Keep execution separate.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-045 E-e13a6bf3, E-3030dbb9. Cold first request waits 109.28 ms and teardown costs 105.34 ms. Eliminating both selected libraries gives 1.154× modeled suite speed if four unselected packages at parity. Increase graph coverage, preserve generated quality and isolate CPU-only args-cli regression before a default recommendation. Persistent compiler 1.257×, suite interval still includes parity.
<!-- SECTION:NOTES:END -->
