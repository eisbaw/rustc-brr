---
id: TASK-169
title: >-
  Parallelize module resolution and static data lowering across the Unicode
  source bundle
status: To Do
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T12:33:00Z'
labels:
  - research
  - wave19
  - native
  - cuda
  - frontend
dependencies:
  - TASK-167
priority: high
ordinal: 172000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-tables. E-ff32725a found 74% less time in the two hottest kernels when removing most rows at fixed byte length. Process the full unchanged SRC4 input on device. Compute token boundaries and table row destinations in parallel. Validate complete expressions without a host row index or a fixed table inventory. Retain the old device and CPU compiler as controls.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Byte match the serial control on both original and edited modules including tables, linkage and deterministic first diagnostics. Cover alternate scalar and tuple forms, empty arrays and a malformed late row. Run stock Unicode consumers and the four-unit graph. Report actual grid and concurrent work with no CPU intermediate results. Match unchanged table and emitted object sizes across schedules. Record clock and background load, and separate short-input sensitivity from full-input latency.
- [ ] #2 Remeasure on GX10. Separate serial and parallel GPU, matched CPU, code-size and scratch changes, isolated untraced time, Nsight timeline and fresh Cargo wall. Include all preparation. No build claim from a kernel ratio.
- [ ] #3 Trace distinct rows handled by distinct lanes over the complete input. Inject two invalid rows and require the earliest diagnostic across repeated schedules. Launch geometry alone is insufficient.
<!-- AC:END -->
