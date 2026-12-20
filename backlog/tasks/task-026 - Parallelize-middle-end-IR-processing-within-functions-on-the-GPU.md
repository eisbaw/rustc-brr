---
id: TASK-026
title: Parallelize middle-end IR processing within functions on the GPU
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T22:45:00Z'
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
- [x] #1 Prove equivalent IR facts and byte-identical native objects against a serial reference. Include difficult CFGs and detect a deliberately corrupted fact. Execute on GX10 in a compiler build and real workload.
- [x] #2 Measure synchronization or work counts, latency and resource use across varying block sizes. Compare against current per-instruction sweeps and CPU. Record prediction, samples and limitations in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Compare a GPU lane per local against serial conflict construction and dead marking on CTA and warp schedules. Validate every per-instance fact before pruning, ELF parity, execution and active dispatch. Time resident replays and compiler/Cargo runs and record Hyp verdict.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Avoid invalid fixed GEN/KILL assumptions for eliminated pure instructions. Consider parallel interference mask construction over live sets using lane reductions with the same deterministic coloring and inspect facts before pruning.

Original GX10 event worker rejected --ir-facts. New probe verifies the actual path and compares every live mask, post-rewrite opcode, conflict row, color and aggregate state before pruning. Deliberate live-bit mutation rejected. Across 4097 pre-pruning bodies the 31-sample warm instance grid dropped 448.352 to 394.976 us with blocks and 270.176 to 231.264 us with warps. H-3d4efda1. Additional schedules must keep UnitSchedule.facts null for concurrent requests, the fact buffer is a single-request probe.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Selectable lane interference and dead marking with exact pre-pruning parity checked on GX10. E-0c3394d4 records the 11.9% instance kernel reduction, E-1eb934ca shows inconclusive 0.994× paired Cargo timing. Keep serial default. QA and architecture GO, local just e2e 3/3 and test 20/20 exit 0. GX10 just worker batch flat, ir-parallel, oracle, coverage, cargo-gpu and both lane differential schedules passed. Compute Sanitizer remains TASK-029.
<!-- SECTION:FINAL_SUMMARY:END -->
