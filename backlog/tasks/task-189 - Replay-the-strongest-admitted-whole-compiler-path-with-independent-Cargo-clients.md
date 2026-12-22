---
id: TASK-189
title: >-
  Replay the strongest admitted whole compiler path with independent Cargo
  clients
status: To Do
assignee: []
created_date: '2026-12-22T15:57:00Z'
labels:
  - research
  - wave21
  - native
  - cargo
  - journey
dependencies:
  - TASK-184
  - TASK-185
  - TASK-186
  - TASK-187
  - TASK-188
priority: high
ordinal: 192000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-admit. Admit from explicit Hyp outcomes including documented rejections. Exercise the strongest usable path without mandatory success of each experiment. Preserve the c7b844e03c compiler and matched CPU variants. Carry TASK-073, TASK-075 and TASK-076 forward for unsupported dependencies and normal developer builds.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use a clean GX10 checkout, ordinary Cargo and equal discovery controls. Compare all five fixed packages, counting every unsupported one. Charge setup, cold and warm runs with 1 and 8 fresh targets and independent edits. Check real binaries, metadata, stock callers, no-op rebuilds, stale changes and interruption. Record CPU placement, pressure, trace overlap and equal work.
- [ ] #2 Freeze choice before trials. Compare ratios and critical paths against pristine and matched CPUs, including changed host costs. Require ten balanced pairs, PRD uncertainty, runtime and correctness gates for any proposed win. Keep direct graph and Cargo results distinct.
<!-- AC:END -->
