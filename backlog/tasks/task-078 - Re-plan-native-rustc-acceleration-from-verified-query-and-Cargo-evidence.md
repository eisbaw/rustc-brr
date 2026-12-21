---
id: TASK-078
title: Re-plan native rustc acceleration from verified query and Cargo evidence
status: To Do
assignee: []
created_date: '2026-12-21T20:55:00Z'
updated_date: '2026-12-21T21:03:00Z'
labels:
  - wave5
  - research
  - planning
dependencies:
  - TASK-077
priority: high
ordinal: 81000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Planning only. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Select the next compiler boundary and workloads using measured critical paths, code quality and coverage. Plan only one more wave while experimental. Write no implementation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Update TESTING.md, assess registered hypotheses with linked evidence, and create reviewed dependency-ordered tasks with explicit test oracles, journeys and end hardening. Include a self-describing re-plan task unless scope is firm. Keep execution separate.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If neither analysis path yields a correct usable result, re-plan early from the concrete blocking evidence. Explicitly defer the conditional expansion tasks and update the dependency graph via CLI before taking that route. A timing miss alone leaves coverage research optional.
<!-- SECTION:NOTES:END -->
