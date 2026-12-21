---
id: TASK-042
title: Build the frozen compiler Cargo workload with two complete GPU dependencies
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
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
