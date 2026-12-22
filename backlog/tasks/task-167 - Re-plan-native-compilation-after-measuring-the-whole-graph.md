---
id: TASK-167
title: Re-plan native compilation after measuring the whole graph
status: Done
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T12:34:00Z'
labels:
  - research
  - wave18
  - planning
dependencies:
  - TASK-166
priority: high
ordinal: 170000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning task only. Re-invoke phase2-backlog-snowball from PRD.md, TESTING.md, Hyp and this wave. Use actual GX10 wall, device execution and quality results to set the next native work. Keep both WebAssembly tasks paused.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Revise test criteria and create the next measured wave with reviewer feedback, user checkpoint and a planning handoff while experimental. Preserve unfinished parity and coverage and the 10x suite goal.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use E-6ab7012f, E-f9fbe50d and E-ff32725a for a measured comparison of the host critical path, GPU parallelism, raw-source scope and runtime.

Wave 19 has four independent candidate tasks TASK-169 through TASK-172, integrated replay TASK-173, audit TASK-174 and planning TASK-175. Architecture requested compiler-state isolation and separation of raw admission from host publication. QA added lane witnesses, earliest diagnostic, allowlisted facts and novel edits. Tooling requested per-variant source identity including Rust and an eight-target launcher selecting the actual variants. Retain the prior baseline after rejection. Use PRD balanced paired confirmation for any runtime verdict. Checkpoint surfaced for priority before execution.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Recorded the reviewed native wave and measurement rules. Host critical path, parallel source processing, raw lexer and code quality are independent experiments. Keep prior implementation gaps open. Both WebAssembly tasks remain paused.
<!-- SECTION:FINAL_SUMMARY:END -->
