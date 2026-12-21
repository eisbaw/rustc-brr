---
id: TASK-055.01
title: Compile pico-args and the args-cli executable with the resident compiler
status: To Do
assignee: []
created_date: '2026-12-21T10:43:00Z'
updated_date: '2026-12-21T17:08:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - coverage
dependencies:
  - TASK-055
parent_task_id: TASK-055
priority: high
ordinal: 60000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Move the complete pinned pico-args library and args-cli binary through the resident path. Reuse the program entry, standard library import and cleanup handling checked on tiny. Include values and types from bench_input.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify all local pico_args and executable native definitions, including entry and reachable specializations, according to the predeclared source or expanded boundary. Check ordinary frozen output, accepted and malformed arguments, panic location and caller cleanup against stock.
- [ ] #2 Reject CPU substitution of a required body and account for every imported symbol. Record measured GX10 stages, selected host work and quality in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use fork 37402e7ca GPU7 extended header (high bit of cgus, personality slot/LSDA/panic-in-cleanup indices beyond WideMap+512) to enable cleanup in libraries separately from Entry and allocator shims. Explicit RUSTC_GPU_PROGRAM=args_cli for the binary. Cargo graph can combine indexed rlibs and the constant path RUSTC_GPU_SOURCE_RLIB=bench_input RUSTC_GPU_SOURCE_CONSTANT=bench_input. Keep original release settings and compare mask=31 with 0. Account for all definitions using source-programs/native_owner.py. During diagnostics compare -Zprint-mono-items=yes name sets with pristine, CGU placements with matched LLVM, -Csave-temps -Cno-prepopulate-passes -Zinline-llvm=no for inventory only. Crate hashes differ between pristine and fork.
<!-- SECTION:NOTES:END -->
