---
id: TASK-158
title: Audit native linking and output quality before broadening coverage
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T11:03:00Z'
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
- [x] #1 Verify real inputs, tools, runtime, transfers, no fallback, edits, matching CPU and host controls, selected executables and negative tests. Check Backlog and Hyp records, original and changed runtime costs and full denominator. Require TASK-155 and TASK-156 evidence or an explicit upstream admission failure preventing the attempt. Audit the failure before re-planning.
<!-- AC:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Architecture and QA GO after binding edits, traces and controls to every recorded attempt, rechecking cold launch and runtime denominators, GNU and consumer binaries, metadata and refusal logs. Both 332-attempt replays, standalone link, quality, policy and prior throughput audits pass. E-73018b37 preserves selected binaries for E-681728f2 and E-c323c5c8. Resolved warm CUDA 1.674x and 1.778x stock but 0.961x and 0.974x matching CPU. E-5a474322 still 3.145x stock runtime. No suite win. TASK-067, TASK-115 and TASK-149 remain open for original semantics and metadata, plus the outstanding coverage tasks.
<!-- SECTION:FINAL_SUMMARY:END -->
