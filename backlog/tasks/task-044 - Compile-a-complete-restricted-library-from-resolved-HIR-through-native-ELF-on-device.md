---
id: TASK-044
title: >-
  Compile a complete restricted library from resolved HIR through native ELF on
  device
status: Done
assignee:
  - '@hir'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T08:06:00Z'
labels:
  - wave3
  - whole-crate
  - frontend
  - hir
dependencies:
  - TASK-039
priority: high
ordinal: 44000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-5420b159. The observed schedule reaches 1.60× when MIR and backend events disappear and 2.20× when type_check_crate also disappears. Test a much earlier entry in candidates/whole-hir. Upload resolved definitions, types, spans and expression indices once. Implement device type checking, construction of control flow and MIR, initialization and ownership checks for a defined Rust subset before the resident optimization and backend. Keep diagnostics and metadata correct. Quantify any duplicated CPU semantic work.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compile an entire ordinary Rust library with branches, loops, typed calls, reference or slice use and multiple functions into a linked client. Require actual GPU-produced analysis and MIR to drive emission. A shadow replay is insufficient.
- [x] #2 Exercise invalid source for type mismatch, use after move or overlapping mutable borrows, and missing initialization. Compare acceptance, source locations and valid executions with rustc. Trace the boundary and report CPU work avoided, remaining work and full costs in Hyp.
- [x] #3 Start before host full_analysis. Supply names and declared signatures only as type inputs, excluding inferred expression types, borrow results and ready MIR. Require device diagnostic receipts on invalid inputs. Disabling a device check or forging acceptance must make the test fail even if stock rustc rejects. Explain how valid device results feed metadata. Reject unsupported constructs.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Serialize indexed resolved HIR before host semantic checks. Build typed CFG, ownership and initialization checks and MIR on device. Feed the resident GPU4 optimizer and backend with no intermediate copies. Exercise native clients, device diagnostic controls, seeded workload and sanitizer traces.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Read-only architecture review, proposed entry points at 52ff6e01b. Confirm against latest fork. Entry at rustc_driver_impl/src/lib.rs:393 after dep-info/interface/early exits before full_analysis. Add Request::Hir selected with tcx.env_var_os in gpu.rs:77 before dep-info, factor gpu.rs:563–598 and whole.rs:504 option checks out, then synchronously compile one HIR image there. Store a validated response in the driver closure. Reject device diagnostics via tcx.dcx().span_fatal with a host Span indexed by HIR node before calling full_analysis. Valid objects stay in memory until host validation/metadata completes. Reuse passes::finish_and_emit_metadata and Linker::codegen_and_build_linker(..., Some(module), true), rustc_interface/src/passes.rs:1383 skips LLVM and queries.rs:135 appends the sole GPU archive object. Report valid-input duplicate CPU full_analysis explicitly. Never call whole::image or gpu::plan, which pull optimized MIR/mono. Restrict explicit #[inline] etc as these bypass the Never threshold (cross_crate_inline.rs:54).
HIR anchors: rustc_middle/src/hir/map.rs:206,239,255,376 tcx.hir_free_items(), hir_item, hir_body and hir_body_owners. Walk ItemKind::Fn {sig,body,has_body,..}, TyKind::{Path,Slice,Ref}, QPath::Resolved + Res::{PrimTy,Def,Local}, binding HirId, raw span table. 'while' is Loop over tail If with generated else break (rustc_ast_lowering/src/expr.rs:784). Use tcx.symbol_name(ty::Instance::mono(tcx, did)) on nongeneric ordinary functions only after rejecting type/const generics (mono panics, instance.rs:549), preserve Never to avoid inferred cross-crate inlining. Device should allocate bounded per-function MIR regions from node counts, produce Item/Ins in device memory, then reuse typed optimizer + allocator + selector + plan + write_object. Validate all capacities and propagate a global device error through subsequent kernels including layout, returning only a diagnostic or an ELF. Never call host validate() on generated MIR. Invalid-source receipt (input digest, function, code, span index) must be checked before invoking rustc CPU checks. A forced-device-acceptance mutation on invalid source should fail the receipt requirement even if CPU rejects later.
Metadata anchor rustc_metadata/src/rmeta/encoder.rs:1176–1210 encodes optimized MIR for reachable generics, cross-crate-inlinable functions or -Zalways-encode-mir. For the HIR subset reject these cases (and hint_mostly_unused, track_caller, special codegen attrs) or verify external-call linkage. For valid builds, host full_analysis still performs check_crate and mir_borrowck at rustc_interface/src/passes.rs:1190,1214; time device stage in tcx.sess.time("gpu_hir", ...) and inspect self-profile event order. Instrument rejected builds separately with a GPU receipt and no host validation marker. For a branch/loop must-init diamond, intersect predecessor definitely-initialized sets, preserving entry boundary on loop backedges; a move of &mut invalidates its old binding, while a function call reborrows unless a genuine move is explicit.

Fork 197f5bc2329f8b4a35024474ff9e320bb4bbb31f and candidates/whole-hir. E-5d318373, D-1f36be47 and D-c4924607 retain the evidence. GX10 just whole-hir exit 0 at runs/whole-hir-urda_iqi. Seven-function inventory and 512 seeded models linked only the device ELF. Every function reached native clients, and 384 inventory and 512 model outputs matched Python and three CPU controls. One HIR upload, six kernels, mapped result. All five designated errors matched rustc primary locations before host checks. Replacing a moved-reference diagnostic with a forced acceptance failed the early-receipt predicate despite CPU rejection. Rebound stale native code failed the edit oracle. All three Compute Sanitizer tools passed on both valid inputs and invalid call. Device checker covers named scalar bindings, direct u64 references and calls, assignments, structured loops and conditionals. No general borrowing, slices or generic specialization. Metadata remains CPU generated. Single-sample cold rustc GPU 349/525 ms vs pristine 28.6/284.7 ms, including 5.85/61.45 ms duplicate CPU analysis. No Cargo speed claim.

Failure history and verification. Fixed initial HIR reference enum arity compile error and elided lifetime support. Reproduced lint rejection leaving an object before moving installation after metadata. Verified exit 1 with no object or archive afterward. One concurrent dev smoke hit missing std while bootstrap rebuilt the sysroot. Re-ran after successful bootstrap. Release just candidate worker batch flat whole-worker, whole-hir, whole-check (GPU1-3), typed-mir (GPU4), oracle --worker, coverage, cargo-gpu and differential exited 0 on GX10. 160 differential programs, 11360 vectors. No required gate skipped. QA reported local Nix just e2e and test exit 0, 31 tests. Both reviewers GO. Bundle restored into an independent temporary bare repo with only base 520023de9, git fsck exit 0. TASK-043 carries concurrency measurements forward and TASK-046 owns conservative reborrow and hardening cases.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Compiled complete restricted Rust libraries directly from resolved HIR to AArch64 ELF. GPU decisions drive diagnostics and native code. E-5d318373 supports functional feasibility, with cold build regressions and full host metadata analysis still present.
<!-- SECTION:FINAL_SUMMARY:END -->
