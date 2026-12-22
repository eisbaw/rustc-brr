---
id: TASK-080
title: >-
  Parallelize validation and ELF construction across complete native HIR
  compilations
status: To Do
assignee: []
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:13:00Z'
labels:
  - research
  - wave6
  - native
  - performance
  - backend
dependencies:
  - TASK-078
priority: high
ordinal: 83000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/parallel-object. E-568ab012 showed single-lane layout took 96–97% of successful kernel time at 192 functions. Replace the serial region from conflict reduction through section planning, imports, relocations, collision checks and symbol emission with resident parallel work. Preserve deterministic order, one upload and one final publication, plus selectable serial GPU and indexed CPU controls. Use the same analysis code on all schedules. Provide a focused Nix Just recipe per TESTING.md. Reuse only source and caller generation from D-8d309fcb. Rebuild and fingerprint current workers and declare any LLVM materialization of unicode-xid.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run both resolved and typed workers on fresh 8, 64 and 192 body sources from D-8d309fcb, plus the real identifier import case. Match original object bytes, facts and stock execution. Two valid functions in different modules sharing one emitted short name must reach the GPU, trigger Duplicate at the second declaration and publish nothing. Keep the full lexer refusal control.
- [ ] #2 Register a crossover criterion before measuring. On GX10 compare whole warm region, first use, packing and process time against serial GPU, identical CPU and pristine. Verify real parallel execution and no intermediate handoff by trace. Retain the slower results and identify the remaining bottleneck.
<!-- AC:END -->
