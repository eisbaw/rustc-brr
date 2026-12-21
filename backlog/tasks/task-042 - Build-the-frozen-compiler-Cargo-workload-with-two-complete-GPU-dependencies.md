---
id: TASK-042
title: Build the frozen compiler Cargo workload with two complete GPU dependencies
status: Done
assignee:
  - '@wholecargo'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T09:10:00Z'
labels:
  - wave3
  - whole-crate
  - journey
  - cargo
dependencies:
  - TASK-041
priority: high
ordinal: 42000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Exercise the developer path from a clean checkout via Nix and Just. Select complete unicode-xid and rustc_lexer rlibs in one ordinary Cargo invocation. Keep sources and profiles unchanged. Exclude capture wrappers from timing. Select entire crates. Keep unselected Cargo units visible.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify cargo build, execution, no-op freshness and edits against the frozen corpus and an independent clean build. Check both archives, device submissions and final consumer, including a stale-result control. Explicitly record any unsupported dev or incremental cases.
- [x] #2 Trace a separate cold build from launch through link. Report native definitions, crate-level work, launch widths, kernel union over wall time, all CPU stages and timing uncertainty in Hyp.
- [x] #3 Implement multi-crate selection consistently in rustc_driver_impl/src/lib.rs early options and gpu.rs routing. Match selection, inlining and MIR options in same-fork LLVM. Verify each library’s receipt. A missed second dispatch, stale same-target backend switch or duplicated CPU implementation must fail verification.
- [x] #4 Preserve the frozen ASCII case. Run the same executable again outside timing on Greek identifiers and combining-mark continuations, comparing output with stock. Prove the executed call path reaches GPU definitions in both libraries and disallow CPU-inline bypass. Record any forced root policy.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Share validated multi-selector and tracked env. Prove activation in both archives and linked CPU client by mutation. Check freshness and edit/rejection behavior. Trace one cold Cargo launch through link and profile independent CPU stages.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architecture review. Unify exact equality at driver lib.rs:235–269, gpu.rs:77–120 and rustc_codegen_ssa/src/codegen_attrs.rs:663–673. Share validated parser and membership, reject malformed empty/duplicates, apply to matching explicit rlibs in GPU and matched LLVM. cross_crate_inline.rs:54 honors #[inline] before Never. Require CPU-to-native first_token and lexer-to-XID calls, patch one linked symbol at a time in disposable executable copies to AArch64 BRK. Require first_token traps on ASCII, each XID root traps on Greek plus combining mark and leaves ASCII unchanged. Check baseline stock and matched CPU executions separately.
For invalidation keep tcx.env_var_os reads unconditionally before write_dep_info (passes.rs:513–526,746–764) and worker file dep. Local target/corpus-preflight/debug/.fingerprint/{unicode-xid,rustc_lexer}*/dep-lib-* each contain 14 bytes and no source paths, unlike bench-input. Verify actual same-target GPU→matched LLVM→GPU with unchanged selector and flags, fresh bits, both archive listings and redispatch, no cargo clean. Do not rely on registry file mtimes. For same-path worker changes use a content-addressed worker path or an explicit tracked digest env. Frozen leaf/public edits change neither registry request. For genuine stale control swap complete responses across the two crates on separate cold capture builds or replay a prior same-crate capture with different -Cmetadata outside timing. Require nonmatching request bytes, original valid receipt, driver wrong whole crate response and no installed target object. Reuse whole-hir/check_hir.py:100–112 + whole-memory/check_memory.py:61–65.

Gate anchors: tools/corpus.py:31–65 empty flags and +7 leaf or +9 public edits, tools/cargo_timing.py:20,46–59 exact units. rustc_session/src/config.rs:3012 maps Cargo --crate-type lib to default Rlib. Test matched LLVM roots and traps too since unselected LLVM driver returns same None. GOT/blr and tail calls can occur. Use isolated α (3 with BIAS) and a plus combining acute (4) to separate XID start and continuation. Nsight cold Cargo traces require PID alongside correlationId across processes, union across contexts.

TASK-041 fork 83f9726b2. Select RUSTC_GPU_INSTANCES=1 for both, RUSTC_GPU_WIDE=rustc_lexer for GPU7. cpu LLVM backend with both selectors still materializes native roots. Update gpu.rs RUSTC_GPU_WIDE validation so it requires membership in the multi-selector rather than whole.as_ref() == Some(&wide), while gpu/whole.rs:image dispatch remains equality with tcx.crate_name. Track env before write_dep_info. GPU7 has 86 distinct functions at 92 placements across 6 CGUs for direct release, 18 imports, 63 allocations, 28 pointers, 86 FDEs. Examples and traps in candidates/whole-lexer/check_lexer.py. Native mutation use is_id_start (direct function reachable); do not patch first_token to return zero because it returns via x8, prefer BRK with require_trap. For unchanged flags assembly metadata may differ between direct rustc and Cargo, record actual selected inventory.

Fork 03dffe536, just whole-cargo passed GX10 runs/whole-cargo-mjw55xg9. AC1 all release clean/noop/edits, target switches and wrong receipt rejection verified, dev unsupported. AC2 0.88032 ms kernel union in a 1471.06 ms traced cold build, raw 3-run direct median GPU 932.51 ms vs pristine 389.53 ms. E-55117ba4 A-7acca9a2 with raw data and measurements. Earlier trace analyser rejected target query ___, now validated separately. AC3 missing dispatch detected even with correct output, complete native archive byte and receipt checks, fresh physical recording, capture excluded from timing. AC4 ASCII, Greek, combining and isolated native traps in both GPU and matched LLVM. No flat control or suite claim. QA and architecture GO after duplicate-root checks, Nix just e2e/test 32 and GX10 whole-instances whole-lexer whole-source cargo-gpu coverage differential and oracle --worker passed.
<!-- SECTION:NOTES:END -->
