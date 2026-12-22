---
id: TASK-176
title: Compile cohorts of real lexer libraries in resident CUDA pipelines
status: Done
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:39:00Z'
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
- [x] #1 On GX10, compile eight independent targets with different source edits and a bad sibling, as well as unchanged 1 and 8 target controls. Map launches and every grouped block range back to unique jobs. Validate closure, panic, allocations, retained linkage, imported products and executable output against serial and stock. Exercise slot reuse, request isolation and recovery.
- [x] #2 Compare original driver and schedules with matched CPU and stock under fixed CPU placement and memory pressure monitoring. Charge queue waits and setup. Report actual overlap, memory, launch and per-unit time, distinct requests per grid, and end-to-end cold and warm Cargo wall.
- [x] #3 Verify two distinct valid requests in a single grid and reject a corrupted range with unchanged counts. Drain partial groups when a peer stalls or fails. Cancel in flight, then reuse the slot after completion and independently validate peer and replacement. Blocks must never require an unscheduled peer for progress.
- [x] #4 Version the placement probe as a Nix/Just command exposing CPU set, widths and worker residency. Verify effective affinity of Cargo children and resident workers.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Test the full 25-stage resolved lexer pipeline on the new single-session path. Compare shared stream, per-thread stream scratch reuse and multi-job grids. Keep release control at 5d10b8d9 and record actual job/block associations.

533c278 implements 25 CUDA stages with one job per grid column, full device scratch per service slot, detached bounded queues and no cross-block wait. Run nix-shell --run 'just lexer-cohort --cpus 5,6,7,8,15,16,17,18 --width 1 8 --residency single' or --residency all. E-9437158d includes raw GX10 timing groups, independent warmup placement samples, CUPTI timelines, per-job yields, memory and signed results. E-339eab27 retained a failed all-resident replay when a bad job arrived alone. Dedicated 50 ms correctness-only window in E-772a9db7 verified the E0499 case with three valid peers, edits and cancellation. Wall and traces stay at 2 ms. CUDA faults still terminate the context. Diagnostic traces use extra device buffers and synchronization. Explicitly exclude them from wall. Slot stream and grouped share the new allocator and launcher. Shared-stream baseline also changes these factors. Partial groups must drain and a request disconnected after grid submission must not publish. No general rustc claim.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-a88db7e6 falsified. Median paired eight-target warm savings versus old shared stream 42.707 and 46.046 ms. Grouping lost 8.859 and 1.728 ms against independent streams. Matched CPU still faster. Distinct edited imports, same-grid error isolation, cancellation followed by reuse, loader and cleanup passed. Warm slots reached four simultaneous lexer launches. Two workspace screens of one release package.
<!-- SECTION:FINAL_SUMMARY:END -->
