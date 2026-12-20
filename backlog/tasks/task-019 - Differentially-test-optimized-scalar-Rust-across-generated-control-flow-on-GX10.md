---
id: TASK-019
title: >-
  Differentially test optimized scalar Rust across generated control flow on
  GX10
status: Done
assignee:
  - '@differential'
created_date: '2026-12-20T19:50:00Z'
updated_date: '2026-12-20T20:33:00Z'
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
- [x] #1 Generate at least 64 seed-replayable scalar programs with varying constants, branch direction, helper call graphs, local reassignments and bounded loops. Exercise wraparound and both sides of comparisons. Compile and run on GX10 through LLVM, GPU and flat CPU at O3. Check O0 on a representative subset.
- [x] #2 Compare outputs to an independent oracle. Require matching worker bytes where the same IR is expected. Save seed, source, commands and first failing input, test a deliberate arithmetic mutation, and reduce and fix any confirmed discrepancy.
- [x] #3 Provide a just recipe, run a CUDA memory checker on a representative optimized workload if available, and log measured coverage, limitations and failures in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Generate deterministic Rust functions and independent modular arithmetic outcomes. Exercise different call graphs and bounded loops at O0 and O3 through native LLVM, flat CPU and CUDA. Compare MIR and ELF bytes, record the first mismatch, require arithmetic mutation rejection, and run Compute Sanitizer.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Initial local just test exited 1 before the harness existed, then 12/12 passed. Each separate arithmetic mutation of case 80 failed at (0,0) as intended. A source change can leave both flat workers equally wrong, so the Python oracle and native LLVM controls run independently. Keep the 160 structural combinations distinct from the 4 seeds. Disassembly infers selector use from stack frames. The sanitizer replay covered the default O3 request only.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 just differential and 3 additional seed runs passed. 45,440 vectors across 160 program shapes and 4 literal sets generated 272,640 correct native results on LLVM, flat CPU8 and CUDA at O0 and O3. Packed MIR and worker ELF matched. Each level reported 128 spills per seed. All four mutations detected. Compute Sanitizer memcheck, synccheck and racecheck passed on the first O3 request. Hyp E-bbea14a5 includes evidence and replay details. Both independent precommit reviews GO and local nix-shell just e2e exited 0 with three smoke cases.
<!-- SECTION:FINAL_SUMMARY:END -->
