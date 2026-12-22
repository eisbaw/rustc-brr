---
id: TASK-127
title: Audit native executable and place results on the exercised compiler paths
status: To Do
assignee: []
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T06:28:00Z'
labels:
  - research
  - wave12
  - audit
  - hardening
dependencies:
  - TASK-126
priority: high
ordinal: 130000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Check the actual new native paths and timing controls after testing. If integration fails, audit the last exercised candidates after documenting the precise dependency change with Backlog.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify isolated failure, ABI and unwind behavior, mixed outputs and independent location mutations. Replay relevant CUDA sanitizers outside the timing series, audit recorded comparisons and repair reproduced defects.
- [ ] #2 Check Hyp judgments and artifact hashes, task graph and documentation with independent QA and architecture review.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Audit the TASK-124 per-CGU manifest and link inputs for missing, duplicate or stale symbols and unexpected LLVM ownership, including unwind and cleanup.
<!-- SECTION:NOTES:END -->
