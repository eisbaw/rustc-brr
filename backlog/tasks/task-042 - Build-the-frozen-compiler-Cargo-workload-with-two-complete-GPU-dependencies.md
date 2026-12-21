---
id: TASK-042
title: Build the frozen compiler Cargo workload with two complete GPU dependencies
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T08:10:00Z'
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
- [ ] #1 Verify cargo build, execution, no-op freshness and edits against the frozen corpus and an independent clean build. Check both archives, device submissions and final consumer, including a stale-result control. Explicitly record any unsupported dev or incremental cases.
- [ ] #2 Trace a separate cold build from launch through link. Report native definitions, crate-level work, launch widths, kernel union over wall time, all CPU stages and timing uncertainty in Hyp.
- [ ] #3 Implement multi-crate selection consistently in rustc_driver_impl/src/lib.rs early options and gpu.rs routing. Match selection, inlining and MIR options in same-fork LLVM. Verify each library’s receipt. A missed second dispatch, stale same-target backend switch or duplicated CPU implementation must fail verification.
- [ ] #4 Preserve the frozen ASCII case. Run the same executable again outside timing on Greek identifiers and combining-mark continuations, comparing output with stock. Prove the executed call path reaches GPU definitions in both libraries and disallow CPU-inline bypass. Record any forced root policy.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Architecture review. Unify exact equality at driver lib.rs:235–269, gpu.rs:77–120 and rustc_codegen_ssa/src/codegen_attrs.rs:663–673. Share validated parser and membership, reject malformed empty/duplicates, apply to matching explicit rlibs in GPU and matched LLVM. cross_crate_inline.rs:54 honors #[inline] before Never. Require CPU-to-native first_token and lexer-to-XID calls, patch one linked symbol at a time in disposable executable copies to AArch64 BRK. Require first_token traps on ASCII, each XID root traps on Greek plus combining mark and leaves ASCII unchanged. Check baseline stock and matched CPU executions separately.
For invalidation keep tcx.env_var_os reads unconditionally before write_dep_info (passes.rs:513–526,746–764) and worker file dep. Local target/corpus-preflight/debug/.fingerprint/{unicode-xid,rustc_lexer}*/dep-lib-* each contain 14 bytes and no source paths, unlike bench-input. Verify actual same-target GPU→matched LLVM→GPU with unchanged selector and flags, fresh bits, both archive listings and redispatch, no cargo clean. Do not rely on registry file mtimes. For same-path worker changes use a content-addressed worker path or an explicit tracked digest env. Frozen leaf/public edits change neither registry request. For genuine stale control swap complete responses across the two crates on separate cold capture builds or replay a prior same-crate capture with different -Cmetadata outside timing. Require nonmatching request bytes, original valid receipt, driver wrong whole crate response and no installed target object. Reuse whole-hir/check_hir.py:100–112 + whole-memory/check_memory.py:61–65.

Gate anchors: tools/corpus.py:31–65 empty flags and +7 leaf or +9 public edits, tools/cargo_timing.py:20,46–59 exact units. rustc_session/src/config.rs:3012 maps Cargo --crate-type lib to default Rlib. Test matched LLVM roots and traps too since unselected LLVM driver returns same None. GOT/blr and tail calls can occur. Use isolated α (3 with BIAS) and a plus combining acute (4) to separate XID start and continuation. Nsight cold Cargo traces require PID alongside correlationId across processes, union across contexts.
<!-- SECTION:NOTES:END -->
