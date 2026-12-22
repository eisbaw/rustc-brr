---
id: TASK-159
title: Re-plan native compilation after real linker measurements
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T11:10:00Z'
labels:
  - research
  - wave17
  - planning
dependencies:
  - TASK-158
priority: high
ordinal: 162000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball from PRD.md, TESTING.md, Hyp and this wave. Use actual GX10 measurements to choose the next native work, including CPU-only dependencies and remaining metadata parity. Leave both WebAssembly tasks paused.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update TESTING.md. File the next measured wave with hardening and a planning handoff while experimental. Record reviewer feedback and user checkpoint. Preserve existing blockers and 10x target.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architecture, QA and tooling reviews tightened the legacy Unicode prebuild and discovery ablation, current-target identity and rehydration, constant propagation evidence, concurrent host admission, eight-job split, fused-kernel evidence, metadata payload comparisons and independent single-target replay. TASK-160 through TASK-167 preserve the 10x target and open coverage blockers.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reviewed and committed TASK-160–167, TESTING.md and follow-up checks. Checkpoint presented, user requested continued autonomous work toward the existing goal. Starting with fresh independent dependency compilation, the recommended path.
<!-- SECTION:FINAL_SUMMARY:END -->
