---
id: TASK-107
title: Exercise the strongest working compiler configuration from fresh Cargo targets
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
labels:
  - research
  - wave9
  - journey
  - profiling
dependencies:
  - TASK-102
  - TASK-103
  - TASK-104
  - TASK-105
  - TASK-106
priority: high
ordinal: 110000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Compare compatible measured policies from the previous tasks in the actual frozen program. Keep separate paths when composition would change the semantics. If a candidate remains unsupported, document the blocker and remove only its dependency from this journey through the CLI. Keep its own criteria open.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run clean builds, edited builds, stock execution and recovery. Trace provider ownership, linked object provenance, dependency ordering, work overlap, metadata publication and actual startup. Report any remaining CPU work.
- [ ] #2 Compare stock and the matching CPU algorithm to CUDA using the grounded rules. Report both thresholds independently and whether any claim merits the frozen suite. State the unresolved full-library and generic prerequisites.
<!-- AC:END -->
