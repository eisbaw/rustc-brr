---
id: TASK-038
title: Allocate AArch64 registers across whole GPU-compiled libraries
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
labels:
  - wave3
  - whole-crate
  - codegen
  - quality
dependencies:
  - TASK-030
priority: high
ordinal: 38000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-73d62aa6 found 104 stack accesses in one 218-instruction GPU-generated function. E-83f57a17 shows a slow stateful client. Replace fixed spills with device-side liveness and allocation over the full control-flow graph, including both limbs, call clobbers, stack slots for escaped addresses and real spills. Keep selection, allocation and ELF emission in one resident pipeline. Use candidates/whole-regalloc.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Check every native call and output against both LLVM controls and independent oracles on Unicode, Adler, state and the 1,026-item table. Force a live value across a loop and a call under pressure. A corrupted assignment must fail the client.
- [ ] #2 Register and judge the stack-traffic and linked-runtime predictions in Hyp. Record compiler latency, code size, static loads/stores and paired runtime ratios with the PRD quality gate. Keep a negative result if the stack or runtime improvement misses.
<!-- AC:END -->
