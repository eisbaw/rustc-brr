---
id: TASK-183
title: Re-plan native GPU compilation from measured Cargo and compiler traces
status: Done
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T15:59:00Z'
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
- [x] #1 Update measurement criteria and record a prioritized reviewed wave in Backlog with its own planning task if still experimental. Carry all unresolved criteria forward and surface the checkpoint before execution.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use the E-4c7817c5 timing and E-f67b6029 attribution checks to separate hardware efficiency, source port, cargo-critical-path and generated-code experiments. Add test grounding first, then use parallel reviewers to inspect the proposed wave and record the next checkpoint.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E-b2220c3e confirms counter denial on the GX10 account, so distinguish actual instrumented lane work and overlap from unknown hardware occupancy. TASK-184 is the activity and host bottleneck screen. TASK-185 and TASK-186 move original source to a resident graph. TASK-187 and TASK-188 tackle metadata and generated program quality. TASK-189 requires five explicit outcomes before comparison, accepting documented rejections with unresolved gates open. TASK-190 covers hardening from TASK-182. TASK-191 replans. Architecture, QA and tooling reviews approved after separating source-only and projected paths, correcting the dependency gate, preserving independent caches and separating execution from build clocks.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Planned TASK-184 through TASK-191 with revised TESTING.md. All three reviews GO. Existing native coverage and quality gates remain open. No change to paused WebAssembly work. Surface autonomous execution checkpoint for the next wave.
<!-- SECTION:FINAL_SUMMARY:END -->
