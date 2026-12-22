---
id: TASK-107
title: Exercise the strongest working compiler configuration from fresh Cargo targets
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:33:00Z'
labels:
  - research
  - wave9
  - journey
  - profiling
dependencies:
  - TASK-102
  - TASK-103
  - TASK-104
  - TASK-105
  - TASK-106
priority: high
ordinal: 110000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Compare compatible measured policies from the previous tasks in the actual frozen program. Keep separate paths when composition would change the semantics. If a candidate remains unsupported, document the blocker and remove only its dependency from this journey through the CLI. Keep its own criteria open.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Run clean builds, edited builds, stock execution and recovery. Trace provider ownership, linked object provenance, dependency ordering, work overlap, metadata publication and actual startup. Report any remaining CPU work.
- [x] #2 Compare stock and the matching CPU algorithm to CUDA using the grounded rules. Report both thresholds independently and whether any claim merits the frozen suite. State the unresolved full-library and generic prerequisites.
- [x] #3 Repeat the closure edit and revert in an isolated Cargo path copy. Require fresh dispatch, changed executed result, changed native text beyond nonce and clean stock equivalence. Compare the independent concurrency measurements with the actual TASK-102 dependency schedule. A replay alone cannot demonstrate Cargo overlap.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-3562ca81. Fuse QIN4-ICD1 inference, parallel validation and register placement under the dual persistent rustc drivers. Compare clean targets and real edits, trace providers, release and dependency timings. Include reader setup, startup, CPU and disabled controls.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use TASK-106 E-4274878b optimized iterator as strongest generated program (still 1.865× stock). TASK-105 resident setup, compare to prior graph. Keep code/runtime and latency independent. Do not infer a GPU-specific win from clean Cargo against stock.

E-3be23011. Full resolved packet 800452 bytes, original warm 3132 us vs typed 1273, projection 29.7 vs 50 ms isolated. Separate first-use inventory 25 ms. Account for typed ABI adapter and avoid treating the seven-word external schema as full impl resolution.

E-3c0c0263. 7.139x ready width-eight gain is upper-stage throughput, not projected Cargo improvement. Single typed input fell 1280→780 us. Fuse validation independently and measure actual readiness.

H-3562ca81 falsified E-098b6365. just iterator-fused. Real Cargo timings + acceptance stamps give unicode-xid → rustc_lexer → compiler with one eligible unit and no measured concurrent eligible requests, as in 102. TASK-104 width eight is throughput only. Cold 530 vs stock 379 and CPU 337 ms, steady 296 vs stock 385 and CPU 271. Paired 0.724x cold, 1.193x steady, program 1.877x. 465ms separate dependency pin preflight. Executed closure edit 174 vs 383 ms once, revert 232 vs 299, API break and repair, real syntax diagnostic + recovery, stale schema, forced host typeck and BIAS/no-op. E-098b6365 stat107.py independently verifies 27 driver tickets. No suite warranted. Whole-library generated fmt, generic solver, native metadata and ownership blockers retained.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Delivered 29 native definitions and sentinel through a single QIN4-ICD1 to optimized ELF region. Nsight 15 kernels. Adapter and metadata still CPU 42 ms, projection 17 ms and GPU work 3 ms. CPU supplies other crates, normal link and external declarations. Only selected API supported. Neither target achieved.
<!-- SECTION:FINAL_SUMMARY:END -->
