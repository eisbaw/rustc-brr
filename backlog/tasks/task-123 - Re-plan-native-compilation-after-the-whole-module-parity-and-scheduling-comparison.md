---
id: TASK-123
title: >-
  Re-plan native compilation after the whole-module parity and scheduling
  comparison
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T06:29:00Z'
labels:
  - research
  - wave11
  - planning
dependencies:
  - TASK-122
priority: high
ordinal: 126000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and the wave 11 Backlog lessons. Plan only the next evidence-supported wave, keep pre-existing obligations and the WebAssembly pause. Write no implementation in this task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Refresh test grounding, decide expansion eligibility and record reviewed dependency-ordered tasks with a real user journey and end-of-wave audit.
- [x] #2 Record reviewers, remaining risks and another self-describing planning handoff while the project remains experimental.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Plan from E-752b458f, E-89caea08 and E-0a5c1a13. Preserve stalled original gates and keep both WebAssembly tasks paused. Prioritize a wider native region, exact original ownership and true generic MIR.

Proposed TASK-124 through TASK-128. Keep the full metadata integration in existing TASK-120 after TASK-119. E-752b458f shows the need to reduce the remaining critical path, including real consumer compilation, independent of those original coverage gates.

Phase2 review. Architecture GO with pinned program metadata session and isolation, QA GO with real cleanup and per-edit invalidation checks, compiler ABI/tooling GO with per-CGU manifests and stale metadata swaps at equal native code. These checks are recorded in TASK-124 through TASK-127 and TASK-120. No change to admission for original coverage, TASK-073 deferred, TASK-061 and TASK-062 paused.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
TESTING.md e5cca13 and task plan 1fb8591. Review corrections included in task notes. Priority checkpoint surfaced. Proceed with executable integration first under the existing autonomous goal, retain independent place work, all prior gates and the WebAssembly pause.
<!-- SECTION:FINAL_SUMMARY:END -->
