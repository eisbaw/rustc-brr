---
id: TASK-080
title: >-
  Parallelize validation and ELF construction across complete native HIR
  compilations
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:22:00Z'
labels:
  - research
  - wave6
  - native
  - performance
  - backend
dependencies:
  - TASK-078
priority: high
ordinal: 83000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/parallel-object. E-568ab012 showed single-lane layout took 96–97% of successful kernel time at 192 functions. Replace the serial region from conflict reduction through section planning, imports, relocations, collision checks and symbol emission with resident parallel work. Preserve deterministic order, one upload and one final publication, plus selectable serial GPU and indexed CPU controls. Use the same analysis code on all schedules. Provide a focused Nix Just recipe per TESTING.md. Reuse only source and caller generation from D-8d309fcb. Rebuild and fingerprint current workers and declare any LLVM materialization of unicode-xid.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Run both resolved and typed workers on fresh 8, 64 and 192 body sources from D-8d309fcb, plus the real identifier import case. Match original object bytes, facts and stock execution. Two valid functions in different modules sharing one emitted short name must reach the GPU, trigger Duplicate at the second declaration and publish nothing. Keep the full lexer refusal control.
- [x] #2 Register a crossover criterion before measuring. On GX10 compare whole warm region, first use, packing and process time against serial GPU, identical CPU and pristine. Verify real parallel execution and no intermediate handoff by trace. Retain the slower results and identify the remaining bottleneck.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-976352a7. Replace the single-lane planner with resident analysis and parallel object construction for both HIR paths. Keep serial and CPU baselines in the same comparison, validate objects and test the duplicate guard on GX10. Use original generation and caller conventions from runs/meas78/experiment.sh, with verified fresh release binaries.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-12d30012, E-28b109d4, E-f29ad74b. Matched 42 successful cold/warm pairs and 12 expected refusals. Both duplicate-span mutations rejected. Six kernels, one upload, no intermediate return. Warm 192 generated resolved bodies from 5696 µs to 211 µs, versus 522 µs serial CPU. Paired 27.05× and 2.49× respectively. Layout 10.54% after scan. Lower and infer dominate. Eight-thread CPU wins all 5 independent pairs at 131 vs 210 µs. Cold worker plus packing 705.7 ms vs pristine 93.4 ms. Identifier is slower and full lexer still refuses. No Cargo claim. See TASK-085 for boundary hardening.
<!-- SECTION:FINAL_SUMMARY:END -->
