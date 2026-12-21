---
id: TASK-065
title: >-
  Compare dense indices, device pointers and tiled arrays for the same query
  graph
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-21T22:14:00Z'
labels:
  - wave5
  - research
  - native
  - layout
dependencies:
  - TASK-064
priority: high
ordinal: 68000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-layout with separate subfolders for each representation. Extend the GPU7 comparison to the measured body graph from the original compiler. Use identical input facts and the same dependency semantics across all layouts.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Time construction, fixups, traversal and end-to-end wall per layout and retain peak bytes per root. Include one skewed real crate and a mixed-size batch. All representations must visit exactly the expected edges and match a CPU reduction. Drop a real edge to test the oracle.
- [x] #2 Report separately which measurements use trace replay. Carry the leading layouts into the native analysis comparison without treating replay as a compile.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-4cf3c619. Measure packed offsets, device pointers and tiled arrays on D-714d19fb. Include construction and transfer costs, CPU reference and one dropped edge. Workload is replay, no compile speed inference.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 E-a5b8e09c. Corrected initial pointer overlap by allocating a separate device pointer array. Complete wall medians for indexed/pointer/tiled in us are 25.488/35.392/39.648 on itertools and 40.160/42.192/58.784 for mixed. Exact CPU outputs and real edge omission rejected across all six graph/layout cells. Reuse dense indices from canonical inputs, and compare pointer amortization on device-built graphs in the native analysis trial. Replay excludes wave discovery and does no semantic work. QA and architecture GO.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Three GPU layouts compared on observed body-query projections. Dense indices led in size and median wall time including construction.
<!-- SECTION:FINAL_SUMMARY:END -->
