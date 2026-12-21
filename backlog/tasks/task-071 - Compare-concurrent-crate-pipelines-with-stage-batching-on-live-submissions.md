---
id: TASK-071
title: Compare concurrent crate pipelines with stage batching on live submissions
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T22:58:00Z'
labels:
  - wave5
  - research
  - native
  - batching
dependencies:
  - TASK-058
  - TASK-063
priority: high
ordinal: 74000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/stage-service. Extend the native GPU7 burst experiment to real submissions from a shared Cargo worker. Keep one immediate dispatch policy and another with a bounded waiting window. Compare independent streams, same-stage mixed-unit grids and grouping by remaining work.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Measure one independent library batch and one dependency chain. Show the observed batch sizes, queue time, first and last completion and kernel overlap, including the serial control. Require correct crate-specific native output. Detect a switched reply.
- [ ] #2 Never wait for units blocked on the current metadata release. Include a bounded flush and one failed peer. Record build wall, per-unit tail delay and throughput. Report when there was no grouping opportunity.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-063 observed no overlap in 24 natural requests, with tens to hundreds of milliseconds between them. Default to dispatching a lone ready unit immediately. Compare per-unit streams, compact and padded stage grids on actual concurrent arrivals without delaying the critical path. Use a short dense-burst screen to estimate a crossover by ready item count and padding. Include new key construction, time to first useful publication, and total wall. Five mixed units and 20 repeated inputs are backend throughput diagnostics only.

H-943d6531. Prior E-7869b21c physical generic arrivals were separated by 146–177 ms (excluding warmup). Use a real independent Cargo graph as a separate test. Separate artificial burst claims from real arrivals.
<!-- SECTION:NOTES:END -->
