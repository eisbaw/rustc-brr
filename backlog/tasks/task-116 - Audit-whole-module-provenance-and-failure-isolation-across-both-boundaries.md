---
id: TASK-116
title: Audit whole-module provenance and failure isolation across both boundaries
status: Done
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T05:19:00Z'
labels:
  - research
  - wave10
  - hardening
  - review
dependencies:
  - TASK-112
  - TASK-113
  - TASK-114
priority: high
ordinal: 119000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Review actual used compiler paths after integration. Challenge generated layouts, generic closure state, dependency and metadata identities, stale artifacts, guards, measured scheduling and feedback into the original tasks.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Run focused negative and sanitizer controls on the live paths. Reconcile CPU/GPU ownership and code quality against preserved raw results. Correct demonstrated issues. Keep incomplete coverage and missing evidence explicit.
- [x] #2 Verify Hyp, evidence references, PRD, docs and Backlog dependencies. If a substantial blocker remains, audit the last executed paths separately and keep incomplete tasks open.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
After documented integration attempts, if a blocker prevents completion of TASK-115, revise the dependency with the Backlog CLI to depend on the completed paths under audit. Record blocked checks and leave the incomplete code tasks open. Do not waive original gates.

TASK-113 architecture follow-up. Challenge EscEnv::bound with extra + Copy predicate where only a pinned FnMut is supported. Require explicit rejection before publication, including where-clause variants.

Audit the executed full lexer paths including the register forwarding variant, both input boundaries, Cargo integration, diagnostic and publication guards. TASK-067 remains open for region and instance parity.

Per the audit contingency, track the latest completed foundations. Full LPB1 delivery runs E-fe68533e and E-511213e7 succeeded, but original region inference and monomorphization parity remain unresolved under TASK-067 and TASK-115. E-86063bba captures the original shared-borrow rejection and the repair, 12 clean sanitizer checks including exact object bytes, E0499/E0502 span comparisons, crossed closure and hardlink probes. No original gate is waived.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Audited completed full-lexer paths. E-86063bba validates E0502 root cause and fix plus twelve sanitized replays. E-fda72271 rejects exact mono parity. E-64bfd706 includes memory traces, completed driver journey and two rejected pilot attempts. All 105 Hyp records assessed, 1,059 objects checked, hashes verified for 212 data records. 117-task dependency graph acyclic. Reviewed PRD and checked 83 documents plus Backlog evidence references. Local Nix just e2e and separate QA and architecture review passed. Original obligations remain open under TASK-067, TASK-068, TASK-069 and TASK-115.
<!-- SECTION:FINAL_SUMMARY:END -->
