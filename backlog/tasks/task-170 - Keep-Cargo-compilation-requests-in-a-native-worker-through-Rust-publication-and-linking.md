---
id: TASK-170
title: >-
  Keep Cargo compilation requests in a native worker through Rust publication
  and linking
status: Done
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T13:02:00Z'
labels:
  - research
  - wave19
  - cargo
  - residency
dependencies:
  - TASK-167
priority: high
ordinal: 173000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-native. Replace per-crate Python processes in the measured path with a compiled Cargo driver and lifetime-scoped service. Reuse initialized host compiler infrastructure only. Run all four real invocations, including original lexer projection, dependency metadata and final GPU link, with fresh source identities. Count actual remaining rustc starts. Never precompile an application dependency.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Record fresh Cargo through-exit, first dispatch to first request, service intervals, publication and executable path on GX10 against 94bce4b, unwrapped stock, the same discovery rules and matching CPU. Separate cold and steady. Count loaded tools, bytes, remaining host operations and all excluded setup.
- [x] #2 Verify imports, diagnostics, fresh identities, no stale executable, two clients, invalidation and restart. Inject a failed producer and require independent progress and repair without silently invoking stock.
- [x] #3 Isolate per-invocation compiler state including arguments, working directory, environment, diagnostics and dep-info. Cancel one active client, reject partial artifacts, and verify independent sibling progress and successful reuse after reset. Compute remaining time against the paired tenfold budget.
- [x] #4 Bind each fresh invocation to its own source and artifact hashes. Deliberately cross receipts between two live clients and require rejection without corrupting either valid output.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-e76fb4e1 F-3c21e98f. Rust client and preloaded compiler service. Isolate mutable state using fresh child processes, keep all four application units fresh. Keep 94bce4b schedule for both driver arms.

GX10 native Cargo wrapper, private preloaded host rustc_driver and five isolated child sessions per build. One compiler image per service, no prebuilt application dependencies. LPB1 projection, publication and program MIR still require the host. Unindexed schedules for both driver arms. E-41ee5412 and E-8e546bd1 falsify H-e76fb4e1. Paired ordinary CUDA improvement vs prior dispatch 1.922x then 1.792x. On the second run, through Cargo exit ms warm stock 416.784, native CPU 166.958, CUDA 230.600. Cached discovery stock 388.627 CPU 163.636 CUDA 161.029, opposite pilot. Cold stock 374.758 CPU 211.355 CUDA 510.774. Request 984216 bytes. Host projection and encoding 26.894/35.936 ms. CUDA worker 19.666 vs CPU 4.392 ms. Traced 52 kernels, 23.152 ms of 302.727, no overlap. Child CPU and RSS excluded by Cargo wait4.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Eight simultaneous fresh Cargo targets stock 769.732, host CPU 277.554 and CUDA 328.537 ms. Four concurrent kernels, 14.476 ms cross-target overlap. Native driver controls passed imports, source and metadata changes, live crossed receipts, GPU diagnostic for a bad producer, cancel during encode, sibling progress, repaired fresh target and restart. Private cancelled output stays in the staging directory for diagnostics. Interruption during publication and same-target recovery tracked in TASK-173. No general GPU win, tenfold goal unmet. Reproduce with just graph-native.
<!-- SECTION:FINAL_SUMMARY:END -->
