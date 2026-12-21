---
id: TASK-055.01
title: Compile pico-args and the args-cli executable with the resident compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:43:00Z'
updated_date: '2026-12-21T17:32:00Z'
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
- [x] #1 Verify all local pico_args and executable native definitions, including entry and reachable specializations, according to the predeclared source or expanded boundary. Check ordinary frozen output, accepted and malformed arguments, panic location and caller cleanup against stock.
- [x] #2 Reject CPU substitution of a required body and account for every imported symbol. Record measured GX10 stages, selected host work and quality in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use post-expansion concrete optimized MIR at mono collection for every pico_args library and args_cli executable native body, including entry, allocator and unwind paths. Use SRC5 for bench_input constant metadata. Compare same inputs with pinned rustc, exercise CLI, cleanup, artifact identity mutations and CUDA sanitizers, then time cold and warm paired builds.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use fork 37402e7ca GPU7 extended header (high bit of cgus, personality slot/LSDA/panic-in-cleanup indices beyond WideMap+512) to enable cleanup in libraries separately from Entry and allocator shims. Explicit RUSTC_GPU_PROGRAM=args_cli for the binary. Cargo graph can combine indexed rlibs and the constant path RUSTC_GPU_SOURCE_RLIB=bench_input RUSTC_GPU_SOURCE_CONSTANT=bench_input. Keep original release settings and compare mask=31 with 0. Account for all definitions using source-programs/native_owner.py. During diagnostics compare -Zprint-mono-items=yes name sets with pristine, CGU placements with matched LLVM, -Csave-temps -Cno-prepopulate-passes -Zinline-llvm=no for inventory only. Crate hashes differ between pristine and fork.

Fork a181ce00c and candidates/source-args, H-cfac3cb0 E-2e5dc90d. GX10 just source-args exit 0 runs/source-args-cpqidw6z, source-programs/check_programs.py exit 0 runs/source-programs-c88wych2 and whole-lexer/check_lexer.py exit 0 runs/whole-lexer-yowxst6k. Both QA gates zero. CUDA memcheck, synccheck and racecheck passed on three selected requests and the external caller. Initial dev compile rejected active cleanup, virtual calls and missing intrinsics (101), x.py rejected a u32 index (1), dev Cargo during temporary sysroot rebuild lacked std (101). Resolved all and reran. Diagnostic inventory initially failed on pristine versus selected placement change (1). Checked seven externalized helpers, including a moved caller conversion, and require matched LLVM placements. Standalone caller initially lacked explicit crate name and type (rustc 1), now passed explicitly. Added hardening notes to TASK-057.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
All selected native definitions audited in release. 78 pico_args and 91 args_cli definitions, 24 and 31 imports, all FDEs. Verified caller cleanup on unwrap panic, typed constant edits, invalid flags, overlap, high vtable slot and rejected an otherwise correct CPU body substitution. Paired cold stock/GPU 0.679×, warm 1.270×, matched warm shared CPU/GPU 1.007×. Warm runtime upper bound 1.268 misses 1.05. Host frontend, MIR, metadata and link remain. No 2×.
<!-- SECTION:FINAL_SUMMARY:END -->
