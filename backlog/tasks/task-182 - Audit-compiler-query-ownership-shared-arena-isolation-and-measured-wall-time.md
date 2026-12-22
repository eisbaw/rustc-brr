---
id: TASK-182
title: Audit compiler query ownership, shared arena isolation and measured wall time
status: Done
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T15:54:00Z'
labels:
  - research
  - wave20
  - review
  - hardening
dependencies:
  - TASK-181
priority: high
ordinal: 185000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconcile the independent candidate experiments, including negative outcomes. Retain earlier admission requirements on unresolved metadata, raw lexer and downstream consumers. Audit HIR source facts and request ownership, lifetime of concurrent device buffers and cancellation recovery, and compare reported phases with actual clocks.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Parallel architecture and QA review against retained artifacts and negative controls. Check worker swaps, original source, compiler flags, stream isolation, phase clocks, PSI, paired ratios and code quality. Record fixes, unsupported capabilities and remaining high-impact risks.
- [x] #2 Recompute paired wall ratios, request unions, cross-target overlap and pressure deltas offline from retained Hyp assets. Reject swapped workers and duplicated requests even when launch counts match.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use retained GX10 E-4c7817c5 with verified SHA256. Reconcile measured groups, Cargo timestamps, per-attempt workers and ownership, query/source provenance, request intervals, PSI, program runtime and raw launch overlap. Reject adversarial swapped workers and reused requests. Replay independently from Hyp assets under Nix, review in parallel and preserve open language and quality limits.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-699a67e1 supported in E-f67b6029. Nix just graph-bulk-audit at d8497467 reads E-4c7817c5 directly. Parallel QA and architecture GO after independent recomputation. Clock, release arguments, PSI, service identities, GPU stream and slot reuse, publication failures, selected query providers and quality checks agree. Audit reuses the benchmark schedule and summaries after matching raw clocks. Eight-target runtime samples reside in group records only. Pre-publication cancellation is not GPU preemption. No evidence of full raw source, original metadata or equivalent code quality. TASK-183 should include final nonce/child and QIN4 trailer validation plus direct publication retry log checks in hardening.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
720 target builds, 1,800 unique requests, 1,008 launches and 45 excluded query audits. All 16 warm matches favor CPU. Four corrupt worker and request controls rejected. Unresolved compiler parity, four unsupported packages, failed runtime threshold, unknown SM utilization and host compilation remain material.
<!-- SECTION:FINAL_SUMMARY:END -->
