---
id: TASK-138
title: Reconcile direct source executables and original MIR integration
status: To Do
assignee: []
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:01:00Z'
labels:
  - research
  - wave14
  - audit
  - hardening
dependencies:
  - TASK-136
  - TASK-137
priority: high
ordinal: 141000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Independently audit the current native candidates. Focus on the cost and behavioral effect of bypassing system linking, execution of emitted instructions, stale Cargo artifacts and original rustc identity. If a candidate fails, record the attempted work and explicitly scope the audit to reproducible results.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Recompute paired wall and CPU attribution from raw data including startup, real Cargo actions, runtime and edits. Ensure output changes after a wrong branch or operand, reject stale source and check exact memory and linker bounds under a relevant sanitizer.
- [ ] #2 QA and architecture review, fix reproduced defects, audit docs, dependency graph and Hyp hashes. Retain all unproven coverage gates.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Recompute startup-inclusive ratios and review disabled, serialized and concurrent settings. Attribute only the difference to the matched native CPU implementation to GPU execution. Do not isolate linker cost by treating the entire tail as link time.
<!-- SECTION:NOTES:END -->
