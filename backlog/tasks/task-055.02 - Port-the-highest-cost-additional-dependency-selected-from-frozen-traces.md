---
id: TASK-055.02
title: Port the highest-cost additional dependency selected from frozen traces
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:43:00Z'
updated_date: '2026-12-21T18:03:00Z'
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
- [x] #1 Verify every selected native definition and caller-owned specialization against an independent pinned inventory. Confirm a consumer reaches GPU-produced code and compare frozen and additional valid and invalid inputs with pristine.
- [x] #2 A missing dispatch, changed feature set or CPU-generated copy of a selected item must fail. Report host stages, dependency releases, quality and measured GX10 costs in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Audit locked caller/library mono inventory and inlining. Compile selected instances as one GPU7 unit per crate with explicit cross-owner calls. Validate linked ownership, behavior, controls and profile GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-048 preregistration H-3f98e00f, before implementation. First complete diagnostic on GX10 runs/coverage-model-45smpuj3/stock.json ranks frozen generic and derive-json registry libraries including proc macros by marginal microseconds saved from deleting the whole compiled unit on the pristine Cargo release DAG. Preserve build script execution, early metadata releases, observed disjoint order and idle gaps. Ties sort ascending by graph, package ID, target. Winner generic registry+https://github.com/rust-lang/crates.io-index#itertools@0.14.0 checksum 2b192c782037fadd9cfa75548310488aabdbf3d2da73885b31bd0abd03351285 features default,use_alloc,use_std. 1130 ms modeled marginal vs 1100 ms serde_derive. Keep this choice even if repeats fluctuate. Locked generic Cargo release profile O3, 16 CGUs, no incremental, eight jobs, default panic/ABI. Boundary is indexed concrete optimized MIR at mono collection including every owned native item and static across all itertools CGUs plus each downstream monomorphization of an itertools definition owned by generic and its required support shims. Use an independent pinned rustc per-CGU mono inventory with instance identity, origin crate, owner and emitted native definition reconciled to archives and executable. Detect inlining or CPU copies of selected logic. Record unselected caller work and before/after inlining inventories. Host runs parsing, expansion, resolution, checking, optimized MIR production, collection, substitution, ABI/layout and metadata, archive and link. Keep either, bench_input and remaining generic caller bodies host-side and include their costs. No build script or proc macro in generic. Include all scripts/macros in the full five-graph Cargo denominator. Measure Cargo launch through native executable exit of build, cold primary, separately persistent, profile separately. Do not extrapolate quality or build speed from deletion.

TASK-055.02 read-only review at 616db92ce. gpu.rs:139–144 skips binaries even with RUSTC_GPU_WHOLE=itertools,generic. codegen_attrs.rs:670–678 forces noinline only on nongeneric rlib methods. Generic trait adaptors still specialize or inline into the generic consumer. Require separately verified native ownership in both units (or metadata-only accounting if a unit has zero bodies), including proof unselected CPU main did not inline any selected bodies via pre/post-Inline MIR scopes. Frozen default/use_alloc/use_std, either 1.19.0, O3/16 CGUs/unwind. runs/inventory022-v3 shows 1,303 itertools and 3 consumer runtime MIR definitions, not native counts. Independent pristine and matched LLVM diagnostics for both Cargo invocations with -Zprint-mono-items=yes, -Zdump-mir=Inline, saved CGU objects plus diagnostic -Cno-prepopulate-passes -Zinline-llvm=no. Reconcile by defining crate, owner CGU, instance/substitutions, linkage and symbol multiplicity before DCE. Include drop glue, shims and static relocations. Reject a missing consumer receipt, altered feature, stale library and duplicate CPU-owned helper even when linking succeeds. Trap a reached consumer specialization or fused caller and one live archive definition if present.
055.02 is explicitly mixed downstream. Emit all itertools CGUs in one indexed submission, plus a separate submission in generic keyed by concrete Instance, original DefId crate, owner and required support-shim closure. Keep either, bench_input and remaining generic caller bodies CPU-owned. Extend rustc_codegen_ssa/src/mono_item.rs:28,68 BOTH predefine and define. Cross-owner internal/linkonce placements need canonical hidden external symbols on the defining side and declarations elsewhere. wide.rs:162 currently rejects missing local defs and :841 rejects static items; add explicit cross-owner import sets, static/vtable handling (rustc_codegen_llvm/src/common.rs:212,258). Block selected-to-CPU MIR inlining before collection via rustc_mir_transform/src/inline.rs:543 and match the policy for LLVM controls. Reconcile all 16 CGUs, inspect inlined scopes, trap an actual tuple/unique specialization in the final binary. Preserve the preregistered O3 and original features even if rankings drift. Independent expected outputs for n = 0, 4, 5, 25, 30, 100 are 1, 1, 13, 307, 449, 449. At 30, eleven triples yield ten distinct perimeters, exposing missed deduplication.

GPU7 program unwind and allocator support landed in fork 37402e7ca. Extend independently to active library cleanups without emitting program entry, and select raw bench_input together with indexed requests. Test mixed graph mask=31 vs 0. Reuse source-programs checks, including independent pristine mono inventory and matched LLVM symbol diagnosis.

Clarification from TASK-055.01. Follow preregistration H-3f98e00f and keep bench_input CPU-side in generic. The earlier recommendation to select raw bench_input does not apply here. Fork a181ce00c provides GPU7 RUSTC_GPU_UNWIND=<crate> for a selected wide library, sharing program LSDA indices without entry adapters. For coverage and timing reuse candidates/source-args/check_args.py and source-programs/native_owner.py. The release mono list can change when helpers move from caller to library. Reconcile this explicitly against pristine, matched LLVM placements, emitted definitions and inlining scopes.

Superseding boundary per user steering before measurement. Retain the same selected dependency, features, optimized MIR boundary, and evidence obligations, but emit ALL generic executable definitions (including all caller-owned itertools specializations, entry and allocator shims) as one GPU7 unit. Emit all itertools definitions as a second whole unit. No split function routing. Bench_input and either remain CPU controls. Count host costs in full.

Fork 80b05f2d85c42351e2401b27aa7873dd74f48eae and regenerated bundle verified locally and against GX10 pristine pin. GX10 just candidate and just worker batch flat whole-worker source-flat-worker exited 0. Final nix-shell just source-itertools exited 0 in runs/source-itertools-c84uqcqm. All 78/355 placements, 56/302 functions (including entry and shims), 8/47 imports, 120/639 call sites, Inline scopes and exact helper delta reconciled. One GPU7 per complete selected unit, all 16 pristine and 8 independent oracle cases, traps, substituted CPU code, altered features, stale archive, lost dispatch, wrong-output and 320-byte return guards passed. CUDA memcheck, synccheck and racecheck passed on both captures. See H-4e62ffd0, E-b42af5ae, raw D-fe787fd2 and D-92a4699b. Cold paired 0.898× warm 1.090×, shared CPU/GPU 1.012 [0.985,1.079], native program 10.67× slower warm. No 2× and severe quality failure. Host frontend through optimized MIR, mono collection, substitution, ABI, packing, metadata, archiving, runtime and link remain. Host-profile removal ceiling including pack 1.063×. Two GPU uploads, no intermediate D2H, one active stream, no inter-crate overlap. Reviewed limitations in TASK-057.
Earlier dev unsupported errors exited 101 and prompted NEON, TLS, stack arguments, bounded large storage, intrinsics and unwind changes. The first release harness exited 1 when LLVM O3 inlined the substitution witness. Fixed using saved matched diagnostic LLVM code. Regressions check_args.py and check_programs.py exited 0 in runs/source-args-q0dh2m5a and runs/source-programs-e815ik5u. check_lexer.py first exited 1 because nine integer arguments now fit. Corrected negative to eleven integers and nine SIMD arguments, rerun exited 0 in runs/whole-lexer-r07hiqhk. Local Nix just e2e and test passed through coordinating QA, 42 tests. No skipped acceptance gates.
<!-- SECTION:NOTES:END -->
