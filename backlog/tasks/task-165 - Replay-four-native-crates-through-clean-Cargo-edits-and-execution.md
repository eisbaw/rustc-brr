---
id: TASK-165
title: Replay four native crates through clean Cargo, edits and execution
status: In Progress
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T12:13:00Z'
labels:
  - research
  - wave18
  - journey
  - cargo
dependencies:
  - TASK-160
  - TASK-162
priority: high
ordinal: 168000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-journey. Clean GX10 checkout with pinned stage1 compilers, original frozen package, discovery controls and actual selected dependencies. Preserve the previous GNU and fused controls, pristine builds, matched CPU and GPU. Measure only admitted paths and keep the frozen suite denominator.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Reconcile fresh single-build totals, cold startup, persistent builds, separate concurrency screen, program runtime, reported dependency graph and transfers. Compare unmodified stock and matching algorithm. State 2x and 10x gaps. No substitution of batch throughput for latency.
- [ ] #2 Independently prime edits to each unit, isolate registry edits in a diagnostic copy, verify invalidation, no-op, wrong input refusal, repair, stock imports, loader and unwind behavior. Reconcile worker and Cargo logs with selected files. If blocked by a preceding failed experiment, retain and explain its failure without claiming journey success.
- [ ] #3 Provide just graph-journey via the development shell, pin clean bundle, tools and worker sources, and retain raw outputs. Exercise consumer edit after restart. Keep the 3.145x program regression visible and require the PRD runtime bound before recommending a default. Run with ordinary discovery if caching fails. Independent concurrency failures do not block this single-build replay.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-5a474322 measured 3.145x stock scaled runtime for the separate static code quality experiment. Use E-c323c5c8 at 3.239x for the repeated fused Cargo control.

H-28bccfc0 F-f1be81c0. Clean replay of stock, matched and resident timings with separate kernel geometry and inter-request gaps. Preserve strict PIE2 restart refusal, compare an explicit verified archive path for edited Cargo graphs. No credit for reusing a timed target or omitting cold startup.
<!-- SECTION:NOTES:END -->
