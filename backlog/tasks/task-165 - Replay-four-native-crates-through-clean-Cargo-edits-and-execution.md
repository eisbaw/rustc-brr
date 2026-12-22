---
id: TASK-165
title: Replay four native crates through clean Cargo, edits and execution
status: Done
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T12:30:00Z'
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
- [x] #1 Reconcile fresh single-build totals, cold startup, persistent builds, separate concurrency screen, program runtime, reported dependency graph and transfers. Compare unmodified stock and matching algorithm. State 2x and 10x gaps. No substitution of batch throughput for latency.
- [x] #2 Independently prime edits to each unit, isolate registry edits in a diagnostic copy, verify invalidation, no-op, wrong input refusal, repair, stock imports, loader and unwind behavior. Reconcile worker and Cargo logs with selected files. If blocked by a preceding failed experiment, retain and explain its failure without claiming journey success.
- [x] #3 Provide just graph-journey via the development shell, pin clean bundle, tools and worker sources, and retain raw outputs. Exercise consumer edit after restart. Keep the 3.145x program regression visible and require the PRD runtime bound before recommending a default. Run with ordinary discovery if caching fails. Independent concurrency failures do not block this single-build replay.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-5a474322 measured 3.145x stock scaled runtime for the separate static code quality experiment. Use E-c323c5c8 at 3.239x for the repeated fused Cargo control.

H-28bccfc0 F-f1be81c0. Clean replay of stock, matched and resident timings with separate kernel geometry and inter-request gaps. Preserve strict PIE2 restart refusal, compare an explicit verified archive path for edited Cargo graphs. No credit for reusing a timed target or omitting cold startup.

GX10 94bce4b fork 12b1bd51. H-28bccfc0 falsified by E-6ab7012f, qualified by E-c2fe62bc E-02f855d5 E-f9fbe50d. First just graph-journey at dea7c3a failed only after sampling on the live SQLite representation check. Fixed the checker. Clean fast-forward then Nix python3 -Bu candidates/graph-journey/run.py, identical worker and tool hashes, new worker processes and fresh targets. Three measured groups per condition. Ordinary warm stock/CPU/CUDA 413.456/346.391/420.244 ms, cold 394.811/388.655/705.149 ms. Cached discovery warm 362.341/306.593/313.328 ms, 102.778/269.237 ms short of paired 2x/10x versus ordinary stock. Scaled runtime 3.163x for ordinary CUDA, 3.199x cached, exploratory only. Prepared controls exclude 418.590 ms setup. Eight separate targets 778.068/601.107/630.390 ms with four active kernels at peak and 10.643 ms cross-target overlap. No suite claim.

Extended PIE2 with immutable inherited products for edits. Stock imports and exact rebuild sets passed leaf, public u16 BIAS, and private lexer and Unicode changes. Controls verified stale receipt rejection, repair, rejected incomplete inheritance, valid no-op, loader, cleanup and invalid sibling. Restart still rejects a leaf edit with absent dependencies. No timing credit for reuse on clean builds. Nsight 22.860 ms active of 505.247 ms, 64.15% kernel time single-block. H-f6016197 supported E-ff32725a matched diagnostic: 1484 to 92 table rows at fixed byte length reduces the two hottest kernels from 5993.536 to 1565.568 us. No hardware counters.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Four-unit replay and edit controls passed at 94bce4b. Resident GPU lost to matched CPU at one and eight targets. No runtime or 2x gate met. Worker restart, coverage and quality remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
