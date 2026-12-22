---
id: TASK-175
title: Re-plan native compiler research from GPU and critical path measurements
status: Done
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T14:04:00Z'
labels:
  - research
  - wave19
  - planning
dependencies:
  - TASK-174
priority: high
ordinal: 178000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball from the PRD, TESTING.md, Hyp and the measured wave. Keep the two WebAssembly tasks paused.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update experimental criteria and plan a reviewed and prioritized next wave only as needed. Carry open coverage and speed gaps forward with a checkpoint before execution.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-6217bc10 separates a 10.86 ms paired CUDA penalty from 75 ms saved by host placement. E-5405a85e measured 200 serialized lexer kernels. Prioritize TASK-179 for end-to-end latency and TASK-176/177 for measured concurrency, then source and metadata. Independent QA, architecture and tooling reviewers approved after adding grouped request ownership, progress and cancellation, source and provider traps, revision isolation, pressure controls and offline reconstruction. TASK-181 requires the five Hyp outcomes including rejections, not completion of failed ports. Scope remains one of five packages. TASK-061 and TASK-062 remain paused. Phase2 execution checkpoint surfaced.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Recorded GX10 controls in TESTING.md and reviewed TASK-176 through TASK-183. Native source, metadata, runtime quality and wall-time gaps remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
