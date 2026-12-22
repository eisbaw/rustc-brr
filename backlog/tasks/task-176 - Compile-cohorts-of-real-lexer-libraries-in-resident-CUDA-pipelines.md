---
id: TASK-176
title: Compile cohorts of real lexer libraries in resident CUDA pipelines
status: In Progress
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:19:00Z'
labels:
  - research
  - wave20
  - native
  - cuda
  - parallel
dependencies:
  - TASK-175
priority: high
ordinal: 179000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-cohort. E-5405a85e measured 200 serialized lexer launches on one stream. Keep all intermediate data on device from the initial resolved input to the terminal product. Compare shared stream, per-slot streams with reusable scratch, and kernels that process the same compiler stage across a queue of independent units in one grid. Carry the indexed Unicode path and native driver. E-559b64c7 changed streams alone without a wall win.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 On GX10, compile eight independent targets with different source edits and a bad sibling, as well as unchanged 1 and 8 target controls. Map launches and every grouped block range back to unique jobs. Validate closure, panic, allocations, retained linkage, imported products and executable output against serial and stock. Exercise slot reuse, request isolation and recovery.
- [ ] #2 Compare original driver and schedules with matched CPU and stock under fixed CPU placement and memory pressure monitoring. Charge queue waits and setup. Report actual overlap, memory, launch and per-unit time, distinct requests per grid, and end-to-end cold and warm Cargo wall.
- [ ] #3 Verify two distinct valid requests in a single grid and reject a corrupted range with unchanged counts. Drain partial groups when a peer stalls or fails. Cancel in flight, then reuse the slot after completion and independently validate peer and replacement. Blocks must never require an unscheduled peer for progress.
- [ ] #4 Version the placement probe as a Nix/Just command exposing CPU set, widths and worker residency. Verify effective affinity of Cargo children and resident workers.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Test the full 25-stage resolved lexer pipeline on the new single-session path. Compare shared stream, per-thread stream scratch reuse and multi-job grids. Keep release control at 5d10b8d9 and record actual job/block associations.
<!-- SECTION:NOTES:END -->
