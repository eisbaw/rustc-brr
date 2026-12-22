---
id: TASK-163
title: Schedule parallel native compilation across independent real Cargo graphs
status: To Do
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:06:00Z'
labels:
  - research
  - wave18
  - native
  - parallel
dependencies:
  - TASK-162
priority: high
ordinal: 166000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-parallel. Run multiple isolated original compiler package builds sharing a single worker. Compare one lane, concurrent lanes and a candidate grouping equal stages across programs when queues allow. Use separate arenas and measured memory bounds. Include the two simultaneously ready dependency units. Avoid claiming concurrency from host intervals.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Measure one, four and eight fresh targets on GX10. Use a fixed total CPU and Cargo job budget across controls. Compare matched CPU, stock, serial GPU and parallel GPU. Record queueing, per-target latency, throughput, memory, overlap of actual kernels and cold costs separately.
- [ ] #2 Exercise distinct source variants per target against stock outside timed trials, a failed sibling and a swapped publication. No stale answers, partial products or CPU fallback. If sharing is impossible record the blocking resource and measure the admitted scale.
- [ ] #3 Use 8, 2 and 1 jobs per process respectively under common fixed affinity including services. Gate starts, isolate cwd, target and request identities. Require per-target device work records for grouped kernels and distinguish batching from overlapping kernels.
<!-- AC:END -->
