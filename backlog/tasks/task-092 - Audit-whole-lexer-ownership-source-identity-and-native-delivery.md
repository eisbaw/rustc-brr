---
id: TASK-092
title: Audit whole-lexer ownership, source identity and native delivery
status: To Do
assignee: []
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:11:00Z'
labels:
  - research
  - wave7
  - hardening
  - review
dependencies:
  - TASK-087
  - TASK-088
  - TASK-089
  - TASK-090
  - TASK-091
priority: high
ordinal: 95000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate review of delivered wave 7 work, including any deferred findings and integrity risks. Check calibration against E-8a5980c4. If a keystone fails after documented attempts, retain its unmet criteria and evidence. Mark dependent work deferred via Backlog, finish independent paths, record the reason, then use backlog task edit TASK-092 --dep with only completed prerequisites or TASK-085 if none. Do this before early review and planning.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Check illegal host providers, dependency substitutions, changed native output, register pair placement, control-flow and cleanup mutations, device bounds, synchronization and stale worker handling on delivered paths. Fix proven defects and verify controls. Scope trusted inputs and untested limits explicitly.
- [ ] #2 Reconcile active ownership and importable native results with the unmodified lexer, timings and 2× and 1.05 goals. Audit Hyp links and commands. Keep TASK-067 through TASK-069 and their conditional expansion open until genuinely satisfied.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-087 QA. Independently test each dependency with the stock caller on the default ABI, since the current combined E0514 guard detects failure from either. TASK-085 capacity test covers two distinct imports with reuse. Inputs are trusted. Check validation bounds wherever newer projections expand authority.
<!-- SECTION:NOTES:END -->
