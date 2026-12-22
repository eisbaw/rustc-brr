---
id: TASK-138
title: Reconcile direct source executables and original MIR integration
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:39:00Z'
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
- [x] #1 Recompute paired wall and CPU attribution from raw data including startup, real Cargo actions, runtime and edits. Ensure output changes after a wrong branch or operand, reject stale source and check exact memory and linker bounds under a relevant sanitizer.
- [x] #2 QA and architecture review, fix reproduced defects, audit docs, dependency graph and Hyp hashes. Retain all unproven coverage gates.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Recompute startup-inclusive ratios and review disabled, serialized and concurrent settings. Attribute only the difference to the matched native CPU implementation to GPU execution. Do not isolate linker cost by treating the entire tail as link time.

E-7ac919ea. Recomputed 111 attempts and 537 requests from raw times and artifacts across three experiments. One-shot memcheck passed both CUDA schedules. Redirecting the model511 call to model512 was detected by the independent ELF check and changed all five outputs. QA omissions of an invalid edit, scan or discovery trace now fail. E-05c5b9a0 confirms private Runtime(Initial) only.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-7ac919ea and E-05c5b9a0 verify the direct executable experiments and private lexer interning. Audited 111 launches, 537 compiler requests, poisoned branches and both CUDA schedules. QA and architecture passed. All 244 datasets verified. Synthetic clean builds benefit strongly from compiler simplification, with small and variable gains over matched parallel CPU. Original MIR publication remains blocked.
<!-- SECTION:FINAL_SUMMARY:END -->
