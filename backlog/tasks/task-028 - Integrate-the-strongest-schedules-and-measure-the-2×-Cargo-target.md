---
id: TASK-028
title: Integrate the strongest schedules and measure the 2× Cargo target
status: To Do
assignee: []
created_date: '2026-12-20T21:54:00Z'
updated_date: '2026-12-20T21:56:00Z'
labels:
  - wave2
  - journey
  - profiling
dependencies:
  - TASK-023
  - TASK-024
  - TASK-025
  - TASK-026
  - TASK-027
  - TASK-031
priority: high
ordinal: 28000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
A developer should be able to select the integrated contender and build the actual suite through Cargo. Choose the combination from evidence before collecting confirmation samples. Keep one command for reproduction. Compare independent candidate paths where combining loses correctness or performance.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use TESTING.md on the entire frozen clean release suite with the matched stage 1 control and verified fork. Show cold and warm outcomes separately, paired intervals per package and geometric mean, real GPU/CPU coverage, failures, executable sizes, and runtime quality evidence. Never claim a suite gain from one package.
- [ ] #2 Reprofile the final configuration on GX10. Exercise no-op and both edit scenarios against clean references where supported and report rejected cases. Assess remaining critical path, the 2× result and each candidate in Hyp.
- [ ] #3 Verify active schedules and per-package dispatches even for identical ELF bytes. Clear inherited overrides. Include explicit CPU-only rows and a same-fork comparison matched for inline restrictions. Reject wrong-role or missing-dispatch measurements.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Freeze selection before randomized balanced confirmation. Cold primary, no post-selection. Include per-package native runtime intervals, clean dev, no-op, leaf and public edits or explicit unsupported outcomes. Match total host budget and separate policy from algorithm.
<!-- SECTION:NOTES:END -->
