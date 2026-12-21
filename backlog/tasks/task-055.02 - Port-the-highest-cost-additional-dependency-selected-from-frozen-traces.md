---
id: TASK-055.02
title: Port the highest-cost additional dependency selected from frozen traces
status: To Do
assignee: []
created_date: '2026-12-21T10:43:00Z'
updated_date: '2026-12-21T14:47:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - coverage
dependencies:
  - TASK-052
  - TASK-053
parent_task_id: TASK-055
priority: high
ordinal: 61000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use the TASK-048 preregistered dependency from generic or derive-json. Cover the complete collected crate under its locked version, features and original Cargo profile. Specify whether the compiler consumes source, expanded input or indexed MIR. Include build scripts and proc macros in the wall clock.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify every selected native definition and caller-owned specialization against an independent pinned inventory. Confirm a consumer reaches GPU-produced code and compare frozen and additional valid and invalid inputs with pristine.
- [ ] #2 A missing dispatch, changed feature set or CPU-generated copy of a selected item must fail. Report host stages, dependency releases, quality and measured GX10 costs in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-048 preregistration H-3f98e00f, before implementation. First complete diagnostic on GX10 runs/coverage-model-45smpuj3/stock.json ranks frozen generic and derive-json registry libraries including proc macros by marginal microseconds saved from deleting the whole compiled unit on the pristine Cargo release DAG. Preserve build script execution, early metadata releases, observed disjoint order and idle gaps. Ties sort ascending by graph, package ID, target. Winner generic registry+https://github.com/rust-lang/crates.io-index#itertools@0.14.0 checksum 2b192c782037fadd9cfa75548310488aabdbf3d2da73885b31bd0abd03351285 features default,use_alloc,use_std. 1130 ms modeled marginal vs 1100 ms serde_derive. Keep this choice even if repeats fluctuate. Locked generic Cargo release profile O3, 16 CGUs, no incremental, eight jobs, default panic/ABI. Boundary is indexed concrete optimized MIR at mono collection including every owned native item and static across all itertools CGUs plus each downstream monomorphization of an itertools definition owned by generic and its required support shims. Use an independent pinned rustc per-CGU mono inventory with instance identity, origin crate, owner and emitted native definition reconciled to archives and executable. Detect inlining or CPU copies of selected logic. Record unselected caller work and before/after inlining inventories. Host runs parsing, expansion, resolution, checking, optimized MIR production, collection, substitution, ABI/layout and metadata, archive and link. Keep either, bench_input and remaining generic caller bodies host-side and include their costs. No build script or proc macro in generic. Include all scripts/macros in the full five-graph Cargo denominator. Measure Cargo launch through native executable exit of build, cold primary, separately persistent, profile separately. Do not extrapolate quality or build speed from deletion.
<!-- SECTION:NOTES:END -->
