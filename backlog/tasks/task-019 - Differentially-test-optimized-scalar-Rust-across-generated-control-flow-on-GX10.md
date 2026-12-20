---
id: TASK-019
title: >-
  Differentially test optimized scalar Rust across generated control flow on
  GX10
status: To Do
assignee: []
created_date: '2026-12-20T19:50:00Z'
labels:
  - hardening
  - correctness
  - differential
dependencies:
  - TASK-015
priority: medium
ordinal: 19000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Pilot and tree sample inputs to a small fixed set of programs. Stress the new optimizer with generated defined-behavior Rust programs to exercise its transformations and register pressure on different control-flow graphs. Distinguish errors common to both flat targets from device-only defects.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Generate at least 64 seed-replayable scalar programs with varying constants, branch direction, helper call graphs, local reassignments and bounded loops. Exercise wraparound and both sides of comparisons. Compile and run on GX10 through LLVM, GPU and flat CPU at O3. Check O0 on a representative subset.
- [ ] #2 Compare outputs to an independent oracle. Require matching worker bytes where the same IR is expected. Save seed, source, commands and first failing input, test a deliberate arithmetic mutation, and reduce and fix any confirmed discrepancy.
- [ ] #3 Provide a just recipe, run a CUDA memory checker on a representative optimized workload if available, and log measured coverage, limitations and failures in Hyp.
<!-- AC:END -->
