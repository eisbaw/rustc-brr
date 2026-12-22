---
id: TASK-148
title: >-
  Compile the real Rust consumer and original lexer exports in one native
  service
status: To Do
assignee: []
created_date: '2026-12-22T09:27:00Z'
labels:
  - research
  - wave16
  - native
  - compiler
  - coverage
dependencies:
  - TASK-144
  - TASK-145
priority: high
ordinal: 151000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/original-program. Extend the combined TASK-124 experiment to take original imported closures, generics and traits from LRM1. Move the entire consuming binary backend to the same GPU context as the original lexer. Keep CPU entry stages explicit. Test the actual frozen release package. Do not rely on the erased callback ABI.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Bridge actual monomorphized consumer MIR and native unwind and link obligations. Validate the original paths in stock/LLVM, indexed CPU and GPU cases. Reject missing calls, wrong symbol owners, swapped dependency and silent fallback. Check E0597 and unwinding after acquiring input.
- [ ] #2 Capture placement, guard boundaries, intermediates, link selection, device time and host time. Measure readiness and blockers across all four crates. Reconcile results against E-99809429. Record exact failed owner and remaining port if unable to emit the whole client.
<!-- AC:END -->
