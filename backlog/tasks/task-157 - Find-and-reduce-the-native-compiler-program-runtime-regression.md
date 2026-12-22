---
id: TASK-157
title: Find and reduce the native compiler program runtime regression
status: To Do
assignee: []
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:11:00Z'
labels:
  - research
  - wave17
  - quality
  - native
  - profiling
dependencies:
  - TASK-151
priority: high
ordinal: 160000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/program-hot. E-9e2d9aaa shows a 3.165x runtime regression. Separate lexer and consumer effects with native and LLVM clients of the same original exports. Sample on GX10. Change the hot native code generator across the module and compare emitted instructions, frame size and hot-path work.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use unmodified checked workload plus scaled and Unicode diagnostics. Include process startup separately. Report code provenance and compare stock and both device schedules. Verify panic and edited output. Attribute output quality and compile-time costs separately. Keep the 1.05 runtime gate.
- [ ] #2 Vary lexer and consumer codegen independently, including stock lexer with native consumer where ABI-compatible. Match linker, runtime, inputs and flags. Run three shuffled groups after warmup. Report any incompatible cell. Require PRD confirmation of 1.05 before a quality claim.
<!-- AC:END -->
