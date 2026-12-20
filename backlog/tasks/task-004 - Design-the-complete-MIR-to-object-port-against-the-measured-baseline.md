---
id: TASK-004
title: Design the complete MIR-to-object port against the measured baseline
status: To Do
assignee: []
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:51:00Z'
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
- [ ] #1 Map query dependencies, generics, CTFE, metadata, incremental invalidation, layouts, drops, unwinding, ABI and debug obligations to CPU or GPU.
- [ ] #2 Specify the supported Rust corpus and rejection diagnostics, buffer lifetimes, memory budget, scheduling and AArch64 relocations. Identify the first runnable program.
- [ ] #3 Define one integration change for the whole region. Record alternatives and measurable predictions in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-003. GX10 evidence E-4751c3d1 and unexplained observation E-940d5bda, run R-1d1e0bc5. See gx10:~/topics/rust_gpu_accel/runs/{cpu-v2,trace-v2,result-v2.json,baseline-v2.sha256}. Removing selected optimized MIR through object work under observed schedule gives only 1.35x suite mean. No workload reaches 2x in this model. Trace overhead and 6–54% unknown wall prohibit a definitive ceiling. Consider earlier work, query services, batching and study larger crates. Keep library rather than library/std for proc_macro.
<!-- SECTION:NOTES:END -->
