---
id: TASK-055.01
title: Compile pico-args and the args-cli executable with the resident compiler
status: To Do
assignee: []
created_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - coverage
dependencies:
  - TASK-055
parent_task_id: TASK-055
priority: high
ordinal: 60000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Move the complete pinned pico-args library and args-cli binary through the resident path. Reuse the program entry, standard library import and cleanup handling checked on tiny. Include values and types from bench_input.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify all local pico_args and executable native definitions, including entry and reachable specializations, according to the predeclared source or expanded boundary. Check ordinary frozen output, accepted and malformed arguments, panic location and caller cleanup against stock.
- [ ] #2 Reject CPU substitution of a required body and account for every imported symbol. Record measured GX10 stages, selected host work and quality in Hyp.
<!-- AC:END -->
