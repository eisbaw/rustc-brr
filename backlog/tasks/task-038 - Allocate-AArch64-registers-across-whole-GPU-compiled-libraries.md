---
id: TASK-038
title: Allocate AArch64 registers across whole GPU-compiled libraries
status: Done
assignee:
  - '@registers'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T07:32:00Z'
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
- [x] #1 Check every native call and output against both LLVM controls and independent oracles on Unicode, Adler, state and the 1,026-item table. Force a live value across a loop and a call under pressure. A corrupted assignment must fail the client.
- [x] #2 Register and judge the stack-traffic and linked-runtime predictions in Hyp. Record compiler latency, code size, static loads/stores and paired runtime ratios with the PRD quality gate. Keep a negative result if the stack or runtime improvement misses.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Implement device CFG liveness and coloring with full ABI preservation for typed memory and scalar modes, test linked clients and mutation, measure stack and program runtime with both controls.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Whole-CFG live sets and register intervals run in lower and lower_memory. GX10 52ff6e01b runs/whole-regalloc-gjl2rd35, H-3c740b3c, E-cb36935b, E-d3da1437, A-ed35c658, D-ebf51e5d. Early Unicode is_xid_start 104 to 12 explicit SP-relative memory instructions. On Unicode, table, Adler, state respectively median allocated / fixed-stack paired client runtime ratios 0.477, 0.361, 0.633, 0.643, all improve. Ratios vs stock LLVM 13.72, 2.48, 21.83, 12.09. All quality gates miss. Diagnostic compiler wall and code sizes retained with raw paired samples. No Cargo claim. x15-based typed accesses outside SP-relative counts. Input assignment corruption broke 255/256 values, restored correct cases passed, mutating an escaped local matched the reference on 256/256. First preflight attempt before source pin refresh rejected stale input as expected. Fresh pin resolved it. Worker toggles require fresh targets and the fixed frame still reserves original slots. Carry register moves and conservative spilling into TASK-039.

QA and architecture GO after local e2e and test gate. GX10 whole-gate-xovjyzor 3x4096 and 9 compute-sanitizer memcheck, synccheck and racecheck passes. Whole-backend, whole-memory, resident-opt, oracle, coverage, cargo-gpu and differential (160 programs, 11360 vectors, mutation detected) all exit 0. No fork changes.
<!-- SECTION:NOTES:END -->
