---
id: TASK-158
title: Audit native linking and output quality before broadening coverage
status: To Do
assignee: []
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:12:00Z'
labels:
  - research
  - wave17
  - hardening
  - review
dependencies:
  - TASK-151
  - TASK-153
  - TASK-154
  - TASK-157
priority: high
ordinal: 161000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Review all attempted linker and runtime experiments with architecture and QA. Require the integrated Cargo replay when admitted. Audit a failed link design if blocked. Include TASK-153 freshness and any new hardening findings. Keep earlier original MIR parity and library coverage blockers explicit.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify real inputs, tools, runtime, transfers, no fallback, edits, matching CPU and host controls, selected executables and negative tests. Check Backlog and Hyp records, original and changed runtime costs and full denominator. Require TASK-155 and TASK-156 evidence or an explicit upstream admission failure preventing the attempt. Audit the failure before re-planning.
<!-- AC:END -->
