---
id: TASK-065
title: >-
  Compare dense indices, device pointers and tiled arrays for the same query
  graph
status: To Do
assignee: []
created_date: '2026-12-21T20:53:00Z'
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
- [ ] #1 Time construction, fixups, traversal and end-to-end wall per layout and retain peak bytes per root. Include one skewed real crate and a mixed-size batch. All representations must visit exactly the expected edges and match a CPU reduction. Drop a real edge to test the oracle.
- [ ] #2 Report separately which measurements use trace replay. Carry the leading layouts into the native analysis comparison without treating replay as a compile.
<!-- AC:END -->
