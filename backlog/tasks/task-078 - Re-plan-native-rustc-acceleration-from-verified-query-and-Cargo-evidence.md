---
id: TASK-078
title: Re-plan native rustc acceleration from verified query and Cargo evidence
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:55:00Z'
updated_date: '2026-12-22T00:14:00Z'
labels:
  - wave5
  - research
  - planning
dependencies:
  - TASK-077
priority: high
ordinal: 81000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Select the next compiler boundary and workloads using measured critical paths, code quality and coverage. Plan only one more wave while experimental. Write no implementation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update TESTING.md, assess registered hypotheses with linked evidence, and create reviewed dependency-ordered tasks with explicit test oracles, journeys and end hardening. Include a self-describing re-plan task unless scope is firm. Keep execution separate.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use phase2-backlog-snowball as directed. Refresh the native test protocol from the failed lexer journey, successful scaling traces, live services and current guards. Create and review one wave of concrete prerequisites then return to execution separately.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If neither analysis path yields a correct usable result, re-plan early from the concrete blocking evidence. Explicitly defer the conditional expansion tasks and update the dependency graph via CLI before taking that route. A timing miss alone leaves coverage research optional.

E-61bdd16b remeasured five clean Cargo packages on commit 1d1772a, 484 builds. 0.637× cold and 1.099× persistent, both miss 2× and 1.05 quality. Development builds overlapped some samples. A sensitivity screen excluding observed interference and replacing two empty strata with fresh paired repeats yielded 0.638× and 1.094×. No real unit overlap observed in the four device traces, kernel fraction 0.12–4.25%. H-6d2b20f4 now has a completed pinned negative probe series. User reconfirmed TASK-061 and TASK-062 paused.

Take early re-plan branch. E-0dbf5144 release Cargo journey failed on both pre-MIR paths. TASK-073 to TASK-076 deferred via TASK-073 dependencies. E-d61477b9 only 114/2190 expressions fall under accepted roots. Cursor mutation and nth, match/loop, derived and generic methods, closures, checked metadata, dependency identity all need a coherent design. Use results from independent TASK-070 to TASK-072 and current-coverage hardening TASK-077.

H-48df2795 supported by E-6b46fdf7. Three fresh paired traces. Even with all eligible work free, only resolved HIR across all four crates leaves positive median budget to halve the compiler package (10.12 ms stock, 11.08 ms disabled). Typed graph-wide misses by 25.52 ms stock, resolved lexer-only misses by 29.07 ms. These are replay bounds. Optimize packing and widen the scope beyond the lexer for any performance claim.

E-e2b89060-4a62-409c-aa1c-6505fbf82137 Nsight replay of failed Cargo journey. Six kernels per submission with no intermediate round trips. Combined graph construction and solver account for 80.31% of typed and 55.96% of resolved kernel time. Attribute those components separately on successful inputs before optimizing the solver.

E-568ab012, H-7c28ff7b falsified on GX10. Successful QIN compilation of 192 functions spends 97.32% of resolved and 96.33% of typed GPU kernel time in single-thread layout. Warm totals 5.73 ms resolved and 5.90 ms typed vs 1.07 and 0.31 ms single CPU worker. Address the whole validation and object publication pipeline with parallel planning, duplicate checks, symbol/relocation order, scans and disjoint emission. Retain the old serial control, include imports, same-name rejection and the failed whole-lexer cases. Real performance evidence needs successful stock consumption. E-5d5fbda1 live scheduler supported the directional compact-over-streams test only, lost vs serial. Generic had no grouping, so do not assume ready crates arrive together.

After TASK-077, hyp check passed 740 records. All 67 hypotheses assessed with evidence and none awaiting review. 50 supported within stated scope, 13 falsified, three weakened, paused JIT inconclusive. All 147 local data records verified for size and SHA. No further WebAssembly work.

Wave 6 in 92b14bc, seven tasks TASK-080–086. Chose graph-wide resolved HIR for latency and the typed path for independent coverage. No promotion or interface freeze. Address the E-568ab012 successful-region bottleneck in parallel planning and publication. Keep the aggregate/method input and importable-library tracks independent. The full lexer and frozen Cargo journey remain open, gating TASK-073–076. Scope deliberately limited to one wave while experimental.

Architecture, QA and tooling initially found plan gaps and then approved the revised files. Removed inferred adjustments from resolved input, required device-side collision, mode-matched stock import and stale links, made the first Cargo proof independent of a QIN service, required clean release controls and defined an early dependency update for failed experiments. TESTING.md records oracles. All 86 dependencies acyclic. Prior executable gates reused without rerunning e2e.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Recorded all Hyp assessments, performance bounds and unresolved candidate limitations. Planned and reviewed the next experimental wave, including a real Cargo edit journey and final hardening. No feature implementation in this task.
<!-- SECTION:FINAL_SUMMARY:END -->
