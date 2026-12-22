---
id: TASK-087
title: >-
  Publish native whole-lexer GPU7 libraries to an independent pristine Rust
  caller
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:15:00Z'
labels:
  - research
  - wave7
  - native
  - abi
dependencies:
  - TASK-085
priority: high
ordinal: 90000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/stock-whole. E-8a5980c4 demonstrates E0514 even with complete GPU7 definitions. Extend the pinned stock ABI opt-in to real GPU6/7 libraries under explicit verified sysroots. Preserve ordinary disabled behavior and require an isolated experiment. Use the full lexer protocol in TESTING.md, Hyp before measurement and a Nix Just recipe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Build both dependencies with one physical GPU submission each on GX10. Require a pristine caller, generic use, direct call trap, matching archive and matched LLVM inventory. Reject wrong ABI pin and mismatched sysroot, and keep E0514 on the earlier default metadata. Verify stock sysroot digest before selecting it. Check downstream unescape_str specialization independently of GPU definitions.
- [x] #2 Account for host analysis, optimization, metadata, packaging and actual device work. Record stock comparison timing and output costs. This control cannot close an early handoff task.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-5ed86615. Extend only the opt-in paired ABI session for GPU6/7. Verify account of host and device ownership and fresh stock clients with generic specialization and actual traps. Keep mismatched and unselected behavior visible.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-730ca6e9, H-5ed86615 supported. GX10 d9e75033. Both libraries imported and executed from pristine Rust. All 14 and 86 matched definitions, three device function traps, separate downstream generic specialization trap, pin and sysroot faults, combined default E0514. Each trace one upload. Fresh process chain 901 ms GPU vs 339 ms stock and 265 ms policy LLVM. CPU typeck, optimized MIR, layouts, metadata and archive still required. Separate default controls tracked in TASK-092.
<!-- SECTION:FINAL_SUMMARY:END -->
