---
id: TASK-035
title: >-
  Compile entire rlibs from indexed mono items through native AArch64 ELF on
  device
status: Done
assignee:
  - '@whole'
created_date: '2026-12-20T23:25:00Z'
updated_date: '2026-12-20T23:43:00Z'
labels:
  - wave2
  - backend
  - whole-crate
dependencies:
  - TASK-028
priority: high
ordinal: 35000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User pivot to large complete stages. Own candidates/whole-backend and fork. One device upload for the entire monomorphized crate including immutable statics. Replace all LLVM code generation for it. General typed GPU lowering, local slots or registers, instruction selection, branch resolution, native data, ABI, symbol relocation and ELF construction. No per-function CPU calls, no CPU assembler, no leaf selector, no source- or symbol-specific lowering. Reject unsupported crate as a unit. Retain rustc CPU semantic queries and metadata as explicit boundaries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prove all mono items of the unmodified unicode-ident 1.0.27 crate reach the GPU including both functions and three statics. Pin an explicit cross-crate inlining policy and matched LLVM control. Run every Unicode scalar on GX10, build real Cargo consumers, verify archive members, static bytes, symbols, relocations and no LLVM CGUs.
- [x] #2 Cover a substantial independent multi-function crate with general arithmetic, branching, loops, table loads and calls. Require one upload and final object readback per crate. Verify changes in inputs change output, unsupported MIR and stale workers fail closed, and no small requests. Capture actual kernel dimensions, bytes, remaining CPU phases, profiles and honest limits in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Enumerate complete mono partitions, pack typed MIR and constant data, implement indexed CUDA pipeline to ELF, test against CPU on Unicode and a many-function table workload.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Fork d9f6b9c3f. Whole-rlib optimized MIR serializer, GPU lowering, frame slots, branch resolution, ELF, data and calls, one upload and one mapped publication. GX10 just preflight whole-backend passed in runs/whole-_7eja0yg. All 1,112,064 scalars, all 65,536 arithmetic cases with independent oracle, changed-data rerun, stale output and bad inputs, Cargo derive-json returned 69. Same never cross-crate inlining in both modes and same per-package opt-level=3 for Cargo host dependency. O0 includes foreign mono items and is rejected. Six CUDA sanitizer replays clean. Common oracle, coverage, cargo-gpu and differential passed. QA and architecture approved. Local just e2e and test passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
All selected mono items compiled by GPU for both test crates. Hyp H-3b553924 and E-1c23e2bd with source identities, timings and trace hashes. Single diagnostics miss 2x. CPU still owns frontend, optimized MIR, mono queries, packing, metadata and archive. Next TASK-036.
<!-- SECTION:FINAL_SUMMARY:END -->
