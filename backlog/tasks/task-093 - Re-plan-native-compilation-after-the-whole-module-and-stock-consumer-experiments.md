---
id: TASK-093
title: >-
  Re-plan native compilation after the whole-module and stock consumer
  experiments
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:52:00Z'
labels:
  - research
  - wave7
  - planning
dependencies:
  - TASK-092
priority: high
ordinal: 96000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp and this wave’s observations. Write no implementation in this task. If the typed region fails use the measured blocker and delivered controls after the review branch in TASK-092. Choose one wave at a depth justified by actual native coverage and charged Cargo costs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update the grounding protocol and review one dependency-ordered wave including user journeys, final hardening and another self-describing planning handoff while experimental. Preserve the existing prerequisites for the deferred real generic workload.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use phase2-backlog-snowball with PRD, TESTING and E-d3614b8a, E-c7c61fff, E-0e1ac76a. Prioritize task 067–069 coverage and the measured bottlenecks in the resident native path. Keep the existing dependencies of 073–076.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reviewed and filed TASK-094 through 100. Real first_token graph includes 27 callable bodies and EOF_CHAR. E-d3614b8a shows four kernels occupy 92% of kernel time, host export alone exceeds the prior 10.12 ms budget. QA, tooling and architecture recommendations incorporated. Separate locked client and frozen tokenize workload, bind artifacts to fresh replies, check changed EOF patterns and values, require successful inference mutations and plan only one experimental wave. No implementation here.
<!-- SECTION:FINAL_SUMMARY:END -->
