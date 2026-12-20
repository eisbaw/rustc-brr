---
id: TASK-010
title: Build crate-batch to test a persistent cross-crate GPU compiler
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
labels:
  - alternate
  - crate-batch
dependencies:
  - TASK-004
references:
  - PRD.md
priority: medium
ordinal: 10000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test Hyp X-6a8672c6 in candidates/crate-batch. Allow independent rustc processes to share a persistent GPU worker. Measure batching versus waiting on the dependency graph.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Define process isolation, cancellation, per-request identity and failure recovery. Verify outputs cannot cross crate or revision boundaries.
- [ ] #2 Run matched single and multi-crate cases, trace arrival and completion times and measure throughput, tail latency, memory and cold startup.
<!-- AC:END -->
