---
id: TASK-099
title: Review native scheduling, source ownership and typed library delivery
status: To Do
assignee: []
created_date: '2026-12-22T01:50:00Z'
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
- [ ] #1 Check ownership, device bounds, barriers, hidden compiler work, metadata and dependency mismatches, bad edits and lifetime controls. Fix demonstrated defects. Reconcile results with native program quality and the phase-specific 2× budget. Audit Hyp links and commands.
- [ ] #2 Keep TASK-067–069 and the deferred 073–076 criteria intact until delivered. Identify which earlier and later entry points now produce executable and importable code.
<!-- AC:END -->
