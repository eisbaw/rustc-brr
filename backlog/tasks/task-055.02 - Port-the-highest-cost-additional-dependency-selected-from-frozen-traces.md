---
id: TASK-055.02
title: Port the highest-cost additional dependency selected from frozen traces
status: To Do
assignee: []
created_date: '2026-12-21T10:43:00Z'
updated_date: '2026-12-21T17:30:00Z'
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

TASK-055.02 read-only review at 616db92ce. gpu.rs:139–144 skips binaries even with RUSTC_GPU_WHOLE=itertools,generic. codegen_attrs.rs:670–678 forces noinline only on nongeneric rlib methods. Generic trait adaptors still specialize or inline into the generic consumer. Require separately verified native ownership in both units (or metadata-only accounting if a unit has zero bodies), including proof unselected CPU main did not inline any selected bodies via pre/post-Inline MIR scopes. Frozen default/use_alloc/use_std, either 1.19.0, O3/16 CGUs/unwind. runs/inventory022-v3 shows 1,303 itertools and 3 consumer runtime MIR definitions, not native counts. Independent pristine and matched LLVM diagnostics for both Cargo invocations with -Zprint-mono-items=yes, -Zdump-mir=Inline, saved CGU objects plus diagnostic -Cno-prepopulate-passes -Zinline-llvm=no. Reconcile by defining crate, owner CGU, instance/substitutions, linkage and symbol multiplicity before DCE. Include drop glue, shims and static relocations. Reject a missing consumer receipt, altered feature, stale library and duplicate CPU-owned helper even when linking succeeds. Trap a reached consumer specialization or fused caller and one live archive definition if present.
055.02 is explicitly mixed downstream. Emit all itertools CGUs in one indexed submission, plus a separate submission in generic keyed by concrete Instance, original DefId crate, owner and required support-shim closure. Keep either, bench_input and remaining generic caller bodies CPU-owned. Extend rustc_codegen_ssa/src/mono_item.rs:28,68 BOTH predefine and define. Cross-owner internal/linkonce placements need canonical hidden external symbols on the defining side and declarations elsewhere. wide.rs:162 currently rejects missing local defs and :841 rejects static items; add explicit cross-owner import sets, static/vtable handling (rustc_codegen_llvm/src/common.rs:212,258). Block selected-to-CPU MIR inlining before collection via rustc_mir_transform/src/inline.rs:543 and match the policy for LLVM controls. Reconcile all 16 CGUs, inspect inlined scopes, trap an actual tuple/unique specialization in the final binary. Preserve the preregistered O3 and original features even if rankings drift. Independent expected outputs for n = 0, 4, 5, 25, 30, 100 are 1, 1, 13, 307, 449, 449. At 30, eleven triples yield ten distinct perimeters, exposing missed deduplication.

GPU7 program unwind and allocator support landed in fork 37402e7ca. Extend independently to active library cleanups without emitting program entry, and select raw bench_input together with indexed requests. Test mixed graph mask=31 vs 0. Reuse source-programs checks, including independent pristine mono inventory and matched LLVM symbol diagnosis.

Clarification from TASK-055.01. Follow preregistration H-3f98e00f and keep bench_input CPU-side in generic. The earlier recommendation to select raw bench_input does not apply here. Fork a181ce00c provides GPU7 RUSTC_GPU_UNWIND=<crate> for a selected wide library, sharing program LSDA indices without entry adapters. For coverage and timing reuse candidates/source-args/check_args.py and source-programs/native_owner.py. The release mono list can change when helpers move from caller to library. Reconcile this explicitly against pristine, matched LLVM placements, emitted definitions and inlining scopes.
<!-- SECTION:NOTES:END -->
