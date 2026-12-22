---
id: TASK-183
title: Re-plan native GPU compilation from measured Cargo and compiler traces
status: In Progress
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T15:55:00Z'
labels:
  - research
  - wave20
  - planning
dependencies:
  - TASK-182
priority: high
ordinal: 186000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball from the PRD, TESTING.md, Hyp results and this wave. Keep WebAssembly paused. Choose the next experiments from measured latency, language gaps and executable quality.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Update measurement criteria and record a prioritized reviewed wave in Backlog with its own planning task if still experimental. Carry all unresolved criteria forward and surface the checkpoint before execution.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use the E-4c7817c5 timing and E-f67b6029 attribution checks to separate hardware efficiency, source port, cargo-critical-path and generated-code experiments. Add test grounding first, then use parallel reviewers to inspect the proposed wave and record the next checkpoint.
<!-- SECTION:PLAN:END -->
