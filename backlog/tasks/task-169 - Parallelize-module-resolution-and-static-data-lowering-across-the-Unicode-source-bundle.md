---
id: TASK-169
title: >-
  Parallelize module resolution and static data lowering across the Unicode
  source bundle
status: Done
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T12:47:00Z'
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
- [x] #1 Byte match the serial control on both original and edited modules including tables, linkage and deterministic first diagnostics. Cover alternate scalar and tuple forms, empty arrays and a malformed late row. Run stock Unicode consumers and the four-unit graph. Report actual grid and concurrent work with no CPU intermediate results. Match unchanged table and emitted object sizes across schedules. Record clock and background load, and separate short-input sensitivity from full-input latency.
- [x] #2 Remeasure on GX10. Separate serial and parallel GPU, matched CPU, code-size and scratch changes, isolated untraced time, Nsight timeline and fresh Cargo wall. Include all preparation. No build claim from a kernel ratio.
- [x] #3 Trace distinct rows handled by distinct lanes over the complete input. Inject two invalid rows and require the earliest diagnostic across repeated schedules. Launch geometry alone is insufficient.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-dd3afb42 F-e8339461. Compare four resident schedules (original and indexed, CUDA and matched C++). Rank tokens and delimiters from raw device source, assign rows independently, preserve source offsets for rejected rows. Run a separate per-lane witness and stock callers.

GX10 E-2751e319 supports H-dd3afb42 for indexed CUDA versus original CUDA only. Service 6241 to 736 us, matched indexed CPU 423 us. Combined change includes 24 one-thread body blocks, indexed jumps in a single resolver thread and parallel table rows. Traced original table stages 5992.672 to 476.576 us, resolver still 369.056 us. Same 16376 byte ELF, 11872 table bytes, 1484 writers in 13 blocks, no host row index. Extra 947484 bytes scratch. Eleven fixtures and stock Unicode consumers passed. Reduced 92-row short input only 1.84x. Direct clock 2411 MHz, sampled load 0 to 5 percent. See just graph-tables.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Three-round screening, original through Cargo exit ms warm stock 397.801, matched CPU 388.242, CUDA 395.501. Median worker union CPU 6.322 ms vs GPU 13.031 ms. Eight fresh targets stock 749.984, CPU 625.757, GPU 648.445. Peak four concurrent kernels, only 4.341 ms cross-target overlap. Lexer 68.598 ms of 83.785 ms active. inferOwners uses one thread per body. No end-to-end CUDA win established. Keep the unindexed baseline available.
<!-- SECTION:FINAL_SUMMARY:END -->
