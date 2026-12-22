---
id: TASK-128
title: Re-plan native coverage from executable and place evidence
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T07:32:00Z'
labels:
  - research
  - wave12
  - planning
dependencies:
  - TASK-127
priority: high
ordinal: 131000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball from PRD.md, TESTING.md, Hyp and the wave 12 Backlog lessons. Re-evaluate the exact native coverage blockers and the measured critical path. Keep WebAssembly paused, retain all existing acceptance gates and plan only the next evidence-supported work. Write no implementation in this task.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Refresh test grounding and decide expansion from the original gates. Record reviewed tasks with dependencies, a real user journey and end-of-wave audit.
- [x] #2 Record reviewers, risks, priority checkpoint and another self-describing planning handoff while the project remains experimental.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Planned TASK-130..133 and updated TESTING.md in 1ab40641. Architecture, QA and tooling reviews approved with clarifications. Added TASK-130 to the remaining TASK-120 dependencies. EOF is distinct from the 35 exports. TASK-131 must isolate consumer sessions and retain one shared library identity. Serial control holds only GPU7 work. TASK-132 checks timing arithmetic. Keep original publication gates and the WebAssembly pause.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Priority checkpoint surfaced for the independent Cargo and device MIR tracks. Original admission stays closed. Planning only. All three reviews incorporated. The experimental wave ends with an explicit audit and planning handoff.
<!-- SECTION:FINAL_SUMMARY:END -->
