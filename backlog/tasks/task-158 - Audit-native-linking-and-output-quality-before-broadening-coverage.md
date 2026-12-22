---
id: TASK-158
title: Audit native linking and output quality before broadening coverage
status: To Do
assignee: []
created_date: '2026-12-22T10:10:00Z'
labels:
  - research
  - wave17
  - hardening
  - review
dependencies:
  - TASK-154
  - TASK-151
priority: high
ordinal: 161000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Review all attempted linker and runtime experiments with architecture and QA. Require the integrated Cargo replay when admitted. Audit a failed link design if blocked. Include TASK-153 freshness and any new hardening findings. Keep earlier original MIR parity and library coverage blockers explicit.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify real inputs, tools, runtime, transfers, no fallback, edits, matching CPU and host controls, selected executables and negative tests. Check Backlog and Hyp records, original and changed runtime costs and full denominator. Require documented attempts on TASK-153 and TASK-155 through TASK-157 before close.
<!-- AC:END -->
