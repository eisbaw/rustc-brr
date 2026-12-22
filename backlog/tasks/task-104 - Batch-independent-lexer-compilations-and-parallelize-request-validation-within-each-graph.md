---
id: TASK-104
title: >-
  Batch independent lexer compilations and parallelize request validation within
  each graph
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
labels:
  - research
  - wave9
  - parallel
  - performance
dependencies:
  - TASK-101
priority: high
ordinal: 107000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-batch compare parallel declaration and dependency processing, per-unit streams and grouped stages. Drive genuinely distinct ready compilations. Keep the serial per-unit reference. Distinguish intrinsic throughput from overlap that Cargo actually permits.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Match individual objects and failures including an isolated bad unit. Check times and ready widths within bodies and across units. Require measured simultaneous work for any overlap claim. Keep the same correctness checks, isolated arenas and one input and result per unit.
- [ ] #2 Compare batch widths, memory, throughput, latency, partial batch waiting and the identical CPU algorithms on GX10. Record current Cargo readiness separately. Preserve slower runs and the one-unit case.
<!-- AC:END -->
