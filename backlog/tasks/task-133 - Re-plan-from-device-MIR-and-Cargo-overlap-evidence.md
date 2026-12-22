---
id: TASK-133
title: Re-plan from device MIR and Cargo overlap evidence
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T07:31:00Z'
updated_date: '2026-12-22T08:03:00Z'
labels:
  - research
  - wave13
  - planning
dependencies:
  - TASK-132
priority: high
ordinal: 136000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp and the wave 13 Backlog results. Choose the next justified native tasks, retain all existing gates and keep both WebAssembly tasks paused. Write no implementation in this task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Refresh the test grounding and decide expansion from the original prerequisites. Record the reviewed tasks and dependencies including a real journey and final audit.
- [x] #2 Record reviewers, unresolved risks and priority checkpoint. Include a self-describing next planning handoff while the project remains experimental.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
QA, architecture and tooling planning reviews support TASK-135 through TASK-139 after corrections. E-164b291a measured the whole post-worker tail. Updated timing attribution, CPU jobs, identity and freshness and executable workload controls. TASK-120 now explicitly depends on TASK-137. User target 10x with unchanged 2x milestone. Both WebAssembly tasks remain paused.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reviewed and committed TASK-135 through TASK-139. Planning checkpoint surfaced for ordering after architecture, tooling and QA review. Current /goal targets 10x GPU wall speed. Default to the source-through-executable candidate for broad timing leverage, retaining original interning, metadata and real suite gates. No WebAssembly changes.
<!-- SECTION:FINAL_SUMMARY:END -->
