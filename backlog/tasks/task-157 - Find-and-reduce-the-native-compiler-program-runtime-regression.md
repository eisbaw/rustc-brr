---
id: TASK-157
title: Find and reduce the native compiler program runtime regression
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:51:00Z'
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
- [x] #1 Use unmodified checked workload plus scaled and Unicode diagnostics. Include process startup separately. Report code provenance and compare stock and both device schedules. Verify panic and edited output. Attribute output quality and compile-time costs separately. Keep the 1.05 runtime gate.
- [x] #2 Vary lexer and consumer codegen independently, including stock lexer with native consumer where ABI-compatible. Match linker, runtime, inputs and flags. Run three shuffled groups after warmup. Report any incompatible cell. Require PRD confirmation of 1.05 before a quality claim.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-9e67f85a. GX10 perf_event_paranoid=4 refuses perf stat cycles:u. Use a user-space diagnostic sampler for our own executables. Keep timing separate from profiling. Baseline E-b183741d already distinguishes LLVM consumers of original native archives from the full native build.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-5a474322 falsifies H-9e67f85a. Static GNU, stock and resolved-native lexer archives, stock, LLVM and both versions on CPU and CUDA. Scaled case GPU7 client with native lexer 5.907 to 5.493ms vs 1.764ms stock. 1.082x paired improvement, still 3.145x stock. Stock lexer plus GPU7 1.183x improvement. Consumer instruction count 4616 to 3391, total frame bytes 8224 to 7584. Scoped edit and after-input panic checks passed. GPU worker 960us to indexed CPU 329us on native archive. Three groups, no approval for 1.05 quality or overall Cargo claims.
<!-- SECTION:FINAL_SUMMARY:END -->
