---
id: TASK-104
title: >-
  Batch independent lexer compilations and parallelize request validation within
  each graph
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:29:00Z'
labels:
  - research
  - wave9
  - parallel
  - performance
dependencies:
  - TASK-101
priority: high
ordinal: 107000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-batch compare parallel declaration and dependency processing, per-unit streams and grouped stages. Drive genuinely distinct ready compilations. Keep the serial per-unit reference. Distinguish intrinsic throughput from overlap that Cargo actually permits.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Match individual objects and failures including an isolated bad unit. Check times and ready widths within bodies and across units. Require measured simultaneous work for any overlap claim. Keep the same correctness checks, isolated arenas and one input and result per unit.
- [x] #2 Compare batch widths, memory, throughput, latency, partial batch waiting and the identical CPU algorithms on GX10. Preserve slower runs and the one-unit case.
- [x] #3 Isolate validation, streams and grouped stages. Require per-unit timestamps within kernels, a serial control and multicore CPU throughput. Defer comparison with actual Cargo readiness to the integrated journey.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-b61342eb. Profile eight independently projected QIN5 variants in original serial, per-unit stream and grouped per-stage schedules. Isolate parallel declaration and dependency validation. Match multicore CPU, negative control and full-batch versus timed partial admission. Verify overlap from device clocks.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If the iterator blocks, use TASK-099 first_token for independent preliminary measurements by recording the blocker and changing the dependency through the CLI. Keep iterator acceptance open.

H-b61342eb supported E-3c0c0263. just iterator-batch. 680 measured trials, 300 final objects, ten isolated E0499 rejections. Instrumented replay peak eight simultaneous units across every grouped stage vs four lowering on streams, one serial. Independent Nsight 300 stage launches, six additional diagnostic copies only. Width 3/5 with synthetic 500-us admission p95 incl wait 1449/1717 us. 81.30 MB arena width eight. Warm pretyped throughput excludes projection 54–85 ms per unit and setup 220 ms.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Parallelized declaration checks and dependency processing and ran eight independently projected graph variants in one grid per stage. 1597 us batch, 5010 units/s vs serial GPU 11404 us original or 6824 us with parallel validation, streams 2232 us, CPU pool 2369 us. Median paired 7.139x combined and 4.280x scheduling alone. Does not predict the width of actual Cargo dependencies.
<!-- SECTION:FINAL_SUMMARY:END -->
