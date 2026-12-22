---
id: TASK-163
title: Schedule parallel native compilation across independent real Cargo graphs
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:46:00Z'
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
- [x] #1 Measure one, four and eight fresh targets on GX10. Use a fixed total CPU and Cargo job budget across controls. Compare matched CPU, stock, serial GPU and parallel GPU. Record queueing, per-target latency, throughput, memory, overlap of actual kernels and cold costs separately.
- [x] #2 Exercise distinct source variants per target against stock outside timed trials, a failed sibling and a swapped publication. No stale answers, partial products or CPU fallback. If sharing is impossible record the blocking resource and measure the admitted scale.
- [x] #3 Use 8, 2 and 1 jobs per process respectively under common fixed affinity including services. Gate starts, isolate cwd, target and request identities. Require per-target device work records for grouped kernels and distinguish batching from overlapping kernels.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-15e63eaa F-c292ea35. TASK-162 trace E-128fb5ad shows 10.446 ms of 23.009 ms kernel union in single-block resolve_modules plus lower_bundle and no kernel overlap. Add a grouped grid with one block per queued SRC4, compare with live independent streams, one-slot GPU, CPU and stock at fixed eight-core budget. Nsight Compute denied access to GB10 performance counters with ERR_NVGPUCTRPERM. Use Nsight Systems correlation and timings, no occupancy claims.

GX10 Nix graph-parallel release E-d54a01ac D-24f967cb and E-32159d18 D-601f8422 falsify H-15e63eaa. Stock / matched CPU / serial GPU / live GPU / grouped GPU steady ms at one target 432/430/445/439/443, four 518/502/524/501/504, eight 747/628/643/629/640. Eight cold live 985 ms versus stock 775. Live 12.73 targets/s, p50 586 ms. 20.009 ms cross-target overlap in 122.205 ms active kernels, peak 3, 416 kernels total. All 200 lexer kernels use stream 7, no lexer overlap. Grouped 15 of 24 steady requests and separate mixed Unicode control grids [2,1,1,1,2,1]. Eight unique marker tables, scalar and removal probes pass, isolated failure leaves seven good, swapped archive rejected.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Four GPU lanes and batched Unicode modules confirm real cross-build device concurrency. The best paired speedup is 1.179 over stock and 0.999 against matched CPU for eight targets. The lexer still serializes.
<!-- SECTION:FINAL_SUMMARY:END -->
