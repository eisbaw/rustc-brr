---
id: TASK-076
title: Try the fastest native policy in an ordinary Cargo developer workflow
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T23:33:00Z'
labels:
  - wave5
  - research
  - journey
  - confirmation
  - deferred
dependencies:
  - TASK-075
  - TASK-071
  - TASK-072
priority: high
ordinal: 79000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-confirmation. Freeze one policy in Hyp. Run the user journey from Nix shell setup to the native executable. Start with one compute-heavy and one metadata-heavy package.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use fresh targets, clean and one edited release build, stock and equivalent CPU controls. Record coverage, timings, startup, size and program runtime. Reject a missed submission. Separate configuration effects from GPU-specific differences.
- [ ] #2 Only if the short screen warrants a suite claim, apply the full frozen comparison and existing 2× and 1.05 gates. Otherwise report the result as exploratory and identify the next performance bottleneck.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Deferred through TASK-073 under the explicit TASK-069 and TASK-078 correctness branch. E-0dbf5144 neither pre-MIR policy produced a usable lexer. Resume only after the native library prerequisite succeeds.
<!-- SECTION:NOTES:END -->
