---
id: TASK-004
title: Design the complete MIR-to-object port against the measured baseline
status: To Do
assignee: []
created_date: '2026-12-20T18:19:00Z'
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
