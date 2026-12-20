---
id: TASK-034
title: Use GPU initialization dataflow in the real Rust borrow checker
status: To Do
assignee: []
created_date: '2026-12-20T23:16:00Z'
updated_date: '2026-12-20T23:16:00Z'
labels:
  - wave2
  - live-port
  - borrowck
  - dataflow
dependencies:
  - TASK-032
  - TASK-033
priority: high
ordinal: 34000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/live-borrowck and the fork. Port the EverInitializedPlaces forward fixed point into the live service. Preserve exact edge effects, argument seeds, StorageDead, unwind behavior and unreachable blocks. GPU results supply actual borrow-checker entry states. Keep other analyses and CPU statement replay explicit.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Audit against original rustc states on all blocks, with errors and accepted programs including reassignments at joins, loops, panic cleanup, closures and large bitsets. Missing and corrupted results fail explicitly. Normal opt-in skips CPU fixed point. Verify expected diagnostics incl E0384.
- [ ] #2 Exercise production and audit on GX10 across all five frozen workloads and the registry graph in combination with the other live passes. Count actual analyses and transferred facts, kernel work, coverage and full build wall separately in Hyp. State optimization and native emission boundaries.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Port all three independent forward fixed points in one submission when supported. Review rustc_borrowck/src/lib.rs get_flow_results and rustc_mir_dataflow Direction, Forward, Analysis and Results. Forward::apply_effects_in_block on bottom and filled inputs derives exact masks for each successor occurrence of state-independent gen/kill in Borrows, MaybeUninitializedPlaces and EverInitializedPlaces. Preserve original seeds, separate original domains for CPU visit_results. No unsound extension to state-dependent MaybeInitializedPlaces in ElaborateDrops. Confirm exact bitsets and diagnostics with corrupt-response audit.
<!-- SECTION:NOTES:END -->
