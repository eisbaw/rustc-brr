---
id: TASK-108
title: Review iterator correctness, concurrency and delivered build claims
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:38:00Z'
labels:
  - research
  - wave9
  - review
  - hardening
dependencies:
  - TASK-107
priority: high
ordinal: 111000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate deferred findings. Review device lifetime and ABI boundaries, scheduling, stale responses, invalidation, diagnostics and archive provenance. Reconcile all claims with raw timings and reachable definitions. If a keystone fails after documented attempts, retain unmet criteria and use the CLI to depend only on completed experiments or TASK-099 for the early review.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Challenge the highest-risk ownership, bounds and delivery cases with negative controls and sanitizer replays on the executed paths. Fix demonstrated failures and verify controls bite.
- [x] #2 Check Hyp judgments, command and evidence links, docs, task dependencies and any remaining blockers to TASK-067–069 and 073–076. Do not waive original whole-library or performance criteria.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-dc6c2c85. Validate launch and codegen assumptions in situ and through mutation. Test mixed and live invalidation with sanitizer replays, verify claims, archival captures and links. Keep original obligations open.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-9447bb7c includes restored execution, source hashes and identical object replay with sanitizers right after just lexer-iterator. Preserve the reversal when consolidating Cargo journey gates. Recheck --all after unknown impl guard now rejects owner 129.

TASK-105 review requests preserving real compiler diagnostics on Cargo failures in resident service. Exercise injected failure in helper with E-4b23f784 providers/providers105.py, which already proves actual compiler refusal and identical projection. Maintain timing attribution to wrapper, rustc helpers and tmpfs as a group.

TASK-106 reviewer follow-up. Guard stack-address forms, escaping widths and local branch spans assumed by candidates/iterator-quality/optimize.cuh before expanding the selector. Replay the optimized original and edit with compute-sanitizer. Validate current CPU-host failure diagnostics survive the iterator driver service.

TASK-103 missing implementation currently denies entire schema before owner 9. Verify unsupported borrowed closure, external inventory and diagnostic provenance. Trial coverage limited to the exact pinned syntax and shape family.

TASK-104 follow-ups. Require timer records for each expected stage and eligible unit in width eight. Guard validation block size for lane 160 signature check. Sanitize mixed invalid unit plus full width.

E-098b6365 includes the promised Cargo syntax diagnostic and 27 ticket/process checks. Add genuine GPU-rejected invalid loan and retry through the same sessions.

H-dc6c2c85 supported by E-8086e9b9. Fused GPU rejected owner 62 E0499 stock bytes [1957,1963), live wrong response refused before encode, 5 requests same PID, 3 published. Fused original/edited and 2 typed batch sets all clean under memcheck/racecheck/synccheck. Memcheck rejected four further inputs. E-098b6365 syntax and stale driver schema also tested. Host mirror guards 4/13. Audit 95 H current incl 74 supported, 17 falsified, 3 weakened, 1 inconclusive paused JIT. 200 data records 113427181 bytes verified, 74 documents link clean, 109 tasks acyclic. No quality, speed or whole-library criteria waived. Before expanding selector validate zero-immediate branches and fixup metadata.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added reproducible just iterator-audit, native Cargo error identity, frame and branch constraints, full stage trace coverage and actual GPU failure recovery. The fused graph handles 30 of 74 bodies. Stock-compatible whole-library metadata and Rust ABI remain unresolved. TASK-067–069 and 073–076 remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
