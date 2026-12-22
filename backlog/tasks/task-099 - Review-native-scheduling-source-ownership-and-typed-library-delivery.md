---
id: TASK-099
title: Review native scheduling, source ownership and typed library delivery
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T02:43:00Z'
labels:
  - research
  - wave8
  - hardening
  - review
dependencies:
  - TASK-094
  - TASK-095
  - TASK-096
  - TASK-097
  - TASK-098
priority: high
ordinal: 102000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate hardening of the executed native paths and deferred findings. If a keystone fails after documented attempts, retain unmet criteria, mark dependents deferred with evidence, finish independent work and use backlog task edit TASK-099 --dep with completed prerequisites only or TASK-092 if none. Do this before early review and planning.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Check ownership, device bounds, barriers, hidden compiler work, metadata and dependency mismatches, bad edits and lifetime controls. Fix demonstrated defects. Reconcile results with native program quality and the phase-specific 2× budget. Audit Hyp links and commands.
- [x] #2 Keep TASK-067–069 and the deferred 073–076 criteria intact until delivered. Identify which earlier and later entry points now produce executable and importable code.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Audit the typed ABI and lifetime boundary, hidden local work and archive publication, including embedded metadata. GX10 declarations99 pilot made stock-invalid lifetime compile to an object. Fix and reprobe. Strengthen TASK-097 comparison of PatExpr and fields. Recheck recorded results and gate/task references.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-c2610f60 trusted release layout. Check structural edits, especially reordered fields, wrong entry signatures, same-spelling constructors, lifetime invalidity on projected paths, shared packed schedule limits and stale dependencies. TASK-094 checks only the last object in its repeat processes. E-dca21e6b verifies slash replacement despite earlier guard. Performance follow-up if relevant in replan: single-lane requests 389 µs, per-body frame lookups could move into collect. Program code quality and CPU projection cost dominate.

TASK-098 review. Count physical requests separately by device and failed publication. Also challenge the embedded lib.rmeta member in a staged archive, not just the standalone rmeta and the native member. Check visibility edit, nonce and layout guards.

097 reviewer follow-up: compare PatField IDs and all typed sites including PatExpr in the structural oracle. CPU pilot all 4 variants showed no additional site discrepancies, includes 22 fields. Check diagnostic-only readbacks, accepted owners vs rejected lanes, type mismatch edits and stale declarations. Warm typed control is default projection, wall measurements pair fast typed with canonical resolved.

H-9abdb08a falsified by E-fbbdd9c5 and E-d2530178 adds a receiver counterexample. H-5c66cc2f supported by E-edd421f3 after resolved binder and declaration checks. All 29 CPU/CUDA replays passed, three sanitizers clean, 21 requests in the Cargo audit, seven published. No claims beyond trusted projections, bounded lexical checks and pinned declarations. Rechecked four resolved inference controls for PatExpr and fields. Hyp check 933 objects and 188 data hashes and lengths, 87 assessments, no pending review. Paused JIT remains inconclusive.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Named declaration, receiver lifetime, metadata and dependency faults fail closed. Cold one-shot 847 vs stock 356 ms plus 11.3x runtime regression. The typed path still cannot meet the earlier whole-graph budget even with free CUDA. The unescape inference path produces ELF only. Typed first_token reaches stock through an adapter. Full stock lexer needs a later MIR entry. TASK-067–069 and 073–076 remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
