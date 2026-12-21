---
id: TASK-053
title: Generate faster native code across complete library call graphs on device
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - quality
dependencies:
  - TASK-048
priority: high
ordinal: 54000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-07e58f87 and E-71e4e698 show that fast compilation can produce poor native code. In candidates/device-ssa port a coherent interprocedural optimizer, scalar replacement, loop simplification, register and spill placement and instruction scheduling across indexed IR. Use the existing GPU-only object writer and a device-side optimization-off control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare matched off/on and stock on stateful, Unicode, Adler, lexer and wide model workloads. Require real transformations and report paired launch-free runtime, text and stack sizes, spills, compile time, memory and quality intervals even if the 1.05 target fails.
- [ ] #2 Prove a wrong transformation fails differential execution. Preserve panic paths and unwinding, aliasing and caller-visible memory, and verify no extra host crossings. Record profiling evidence and unexplained regressions in Hyp.
- [ ] #3 Show how source, typed and wide MIR reach the shared optimizer and its on-device writer. Report each transformation group separately with on/off runs and the same accepted input and output contracts.
<!-- AC:END -->
