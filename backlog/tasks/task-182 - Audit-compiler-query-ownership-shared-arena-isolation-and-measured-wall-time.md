---
id: TASK-182
title: Audit compiler query ownership, shared arena isolation and measured wall time
status: To Do
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:03:00Z'
labels:
  - research
  - wave20
  - review
  - hardening
dependencies:
  - TASK-181
priority: high
ordinal: 185000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconcile the independent candidate experiments, including negative outcomes. Retain earlier admission requirements on unresolved metadata, raw lexer and downstream consumers. Audit HIR source facts and request ownership, lifetime of concurrent device buffers and cancellation recovery, and compare reported phases with actual clocks.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Parallel architecture and QA review against retained artifacts and negative controls. Check worker swaps, original source, compiler flags, stream isolation, phase clocks, PSI, paired ratios and code quality. Record fixes, unsupported capabilities and remaining high-impact risks.
- [ ] #2 Recompute paired wall ratios, request unions, cross-target overlap and pressure deltas offline from retained Hyp assets. Reject swapped workers and duplicated requests even when launch counts match.
<!-- AC:END -->
