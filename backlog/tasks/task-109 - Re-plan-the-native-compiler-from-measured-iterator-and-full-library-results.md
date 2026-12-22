---
id: TASK-109
title: Re-plan the native compiler from measured iterator and full-library results
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:43:00Z'
labels:
  - research
  - wave9
  - planning
dependencies:
  - TASK-108
priority: high
ordinal: 112000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp and the wave 9 findings. Plan only to the depth justified by evidence. Preserve the earlier library, generic, metadata and real Cargo obligations. Write no implementation in this task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update test grounding with the measured bottlenecks and actual coverage. Review and file a dependency-ordered wave including user journeys and hardening.
- [x] #2 Record review decisions, retain existing unfinished work and include another self-describing planning handoff while experimental.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use E-098b6365 for the actual Cargo cost and E-3be23011 stock THIR for missing families. Plan across generated methods, callbacks and native library boundaries. No new performance claim. Preserve all deferred obligations.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Recorded the 74-body inventory and GX10 costs in TESTING.md and filed TASK-110 through TASK-117. Parallel QA, architecture and ABI review led to explicit ownership of full publication in 115, fresh generic negative controls, panic/drop checks and a blocked integration audit route. TASK-114 is independent given 41.97 ms adapter and metadata cost. Retain all unfinished gates and the WebAssembly pause.
<!-- SECTION:FINAL_SUMMARY:END -->
