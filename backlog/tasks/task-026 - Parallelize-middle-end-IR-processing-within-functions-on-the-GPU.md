---
id: TASK-026
title: Parallelize middle-end IR processing within functions on the GPU
status: To Do
assignee: []
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T21:55:00Z'
labels:
  - wave2
  - gpu
  - ir
dependencies:
  - TASK-023
priority: high
ordinal: 26000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/ir-parallel. Implement a different intra-function parallel IR algorithm such as block summaries with parallel prefix transfer, frontier liveness or parallel interference construction. Use the result for actual emitted code, including loops, joins and spills.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prove equivalent IR facts and byte-identical native objects against a serial reference. Include difficult CFGs and detect a deliberately corrupted fact. Execute on GX10 in a compiler build and real workload.
- [ ] #2 Measure synchronization or work counts, latency and resource use across varying block sizes. Compare against current per-instruction sweeps and CPU. Record prediction, samples and limitations in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Avoid invalid fixed GEN/KILL assumptions for eliminated pure instructions. Consider parallel interference mask construction over live sets using lane reductions with the same deterministic coloring and inspect facts before pruning.
<!-- SECTION:NOTES:END -->
