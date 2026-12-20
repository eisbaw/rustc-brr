---
id: TASK-017
title: Attribute and reduce the cold CUDA worker exit penalty on GX10
status: To Do
assignee: []
created_date: '2026-12-20T19:45:00Z'
updated_date: '2026-12-20T19:48:00Z'
labels:
  - research
  - profiling
  - cuda
dependencies:
  - TASK-016
priority: medium
ordinal: 17000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-016 observed 105.7 ms median cold path after subtracting setup, launch and wait from worker wall, with a separate strace showing about 98 ms between final stdout and ELF file write by rustc. Distinguish CUDA context shutdown, process exit and remaining CPU validation/IPC before claiming cold startup alone explains the penalty.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Measure default and explicit legal cleanup variants on GX10, accounting for time through child exit and parent wait. Preserve error handling and verify no GPU allocations or processes leak.
- [ ] #2 Repeat balanced linked sweep with fixed compiler and unchanged worker binaries for controls. Publish cold and persistent results with native checks and trace checksums in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-016. See Hyp E-5d747e0d and D-f78023f2 for strace, CUDA and per-trial observations. Cold exit gap includes 50.54 ms in wait4. One-shot setup includes input and H2D. Avoid summing overlapping device and host times.
<!-- SECTION:NOTES:END -->
