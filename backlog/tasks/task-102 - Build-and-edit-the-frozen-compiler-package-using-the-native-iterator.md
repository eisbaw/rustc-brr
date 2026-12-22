---
id: TASK-102
title: Build and edit the frozen compiler package using the native iterator
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
labels:
  - research
  - wave9
  - journey
  - cargo
dependencies:
  - TASK-101
priority: high
ordinal: 105000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-cargo connect the iterator object to stock metadata and the real frozen program through a checked wrapper. Keep the experiment in isolated targets. This is the stock-client milestone for TASK-068 and TASK-069. A restricted archive cannot establish full library coverage.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use the frozen compiler and separate disposable API edit journeys in TESTING.md. Check provenance of both entries, traps, stale substitutions, invalid lifetime, no-op and repair. Report every CPU stage and library limitation.
- [ ] #2 Screen stock, disabled, CPU mirror and CUDA end to end on GX10. Include startup, physical counts, sizes and runtime. Recompute the latency budget and show which work could affect the 2× and 1.05 gates.
<!-- AC:END -->
