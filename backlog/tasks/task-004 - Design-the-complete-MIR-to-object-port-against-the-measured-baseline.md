---
id: TASK-004
title: Design the complete MIR-to-object port against the measured baseline
status: Done
assignee:
  - '@design'
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:54:00Z'
labels:
  - architecture
  - resident-mir
dependencies:
  - TASK-003
references:
  - PRD.md
priority: high
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Walk rustc_mir_transform through rustc_monomorphize, rustc_codegen_ssa and linking. Revisit the boundary if the measured ceiling is too low.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Map query dependencies, generics, CTFE, metadata, incremental invalidation, layouts, drops, unwinding, ABI and debug obligations to CPU or GPU.
- [x] #2 Specify the supported Rust corpus and rejection diagnostics, buffer lifetimes, memory budget, scheduling and AArch64 relocations. Identify the first runnable program.
- [x] #3 Define one integration change for the whole region. Record alternatives and measurable predictions in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Map pinned rustc queries to one opt-in object boundary, establish the supported native test program, assign device stages and host checks, then record predictions and the next decision from GX10 data.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-003. GX10 evidence E-4751c3d1 and unexplained observation E-940d5bda, run R-1d1e0bc5. See gx10:~/topics/rust_gpu_accel/runs/{cpu-v2,trace-v2,result-v2.json,baseline-v2.sha256}. Removing selected optimized MIR through object work under observed schedule gives only 1.35x suite mean. No workload reaches 2x in this model. Trace overhead and 6–54% unknown wall prohibit a definitive ceiling. Consider earlier work, query services, batching and study larger crates. Keep library rather than library/std for proc_macro.

Pinned compiler query graph checked. A consumer of optimized_mir can steal runtime input during validation. Select object-only output and reject stolen bodies. CPU still owns drop elaboration, CTFE and borrow checking. Replay evidence E-4751c3d1 motivates earlier-work and shared-worker experiments.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Defined the integrated port in candidates/resident-mir/README.md with CPU and device ownership, rejection policy, arena budget, generic loop fixture, AArch64 call relocations and next boundary experiments. Added three predictions P-8524ba3b, P-1fe8903a and P-9412d2a7. Light documentation gate passed with 13 valid links, hyp check (22 objects) and nix-shell just e2e native smoke (exit 0). GPU execution belongs to TASK-006.
<!-- SECTION:FINAL_SUMMARY:END -->
