---
id: TASK-016
title: >-
  Profile the rustc and transport costs outside GPU execution on the 4096-export
  workload
status: To Do
assignee: []
created_date: '2026-12-20T19:38:00Z'
labels:
  - research
  - profiling
dependencies:
  - TASK-014
priority: medium
ordinal: 16000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
GX10 scale-a6c6eyw4 at 4096 exports measured 366.247 ms median outside pack-through-publication vs 10.872 ms packing, 7.849 ms after packing including 1.757 ms service. Both flat CPU and warm GPU beat LLVM equally on linked O0 builds. Identify where the time outside worker execution goes before considering earlier offload.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Attribute the outside interval to startup, analysis including MIR production, teardown and residual using separate traces of pristine LLVM and matched flat CPU and GPU.
- [ ] #2 Decompose packing, IPC, queueing, transfer and publication for each backend. Test a targeted change against the same balanced independent-export sweep with native checks and report the end-to-end effect and remaining uncertainty in Hyp.
<!-- AC:END -->
