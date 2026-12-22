---
id: TASK-107
title: Exercise the strongest working compiler configuration from fresh Cargo targets
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:24:00Z'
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
- [ ] #1 Run clean builds, edited builds, stock execution and recovery. Trace provider ownership, linked object provenance, dependency ordering, work overlap, metadata publication and actual startup. Report any remaining CPU work.
- [ ] #2 Compare stock and the matching CPU algorithm to CUDA using the grounded rules. Report both thresholds independently and whether any claim merits the frozen suite. State the unresolved full-library and generic prerequisites.
- [ ] #3 Repeat the closure edit and revert in an isolated Cargo path copy. Require fresh dispatch, changed executed result, changed native text beyond nonce and clean stock equivalence. Compare the independent concurrency measurements with the actual TASK-102 dependency schedule. A replay alone cannot demonstrate Cargo overlap.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use TASK-106 E-4274878b optimized iterator as strongest generated program (still 1.865× stock). TASK-105 resident setup, compare to prior graph. Keep code/runtime and latency independent. Do not infer a GPU-specific win from clean Cargo against stock.

E-3be23011. Full resolved packet 800452 bytes, original warm 3132 us vs typed 1273, projection 29.7 vs 50 ms isolated. Separate first-use inventory 25 ms. Account for typed ABI adapter and avoid treating the seven-word external schema as full impl resolution.
<!-- SECTION:NOTES:END -->
