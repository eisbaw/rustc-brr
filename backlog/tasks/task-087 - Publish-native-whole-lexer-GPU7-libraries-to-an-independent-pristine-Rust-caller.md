---
id: TASK-087
title: >-
  Publish native whole-lexer GPU7 libraries to an independent pristine Rust
  caller
status: To Do
assignee: []
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:06:00Z'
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
- [ ] #1 Build both dependencies with one physical GPU submission each on GX10. Require a pristine caller, generic use, direct call trap, matching archive and matched LLVM inventory. Reject wrong ABI pin and mismatched sysroot, and keep E0514 on the earlier default metadata. Verify stock sysroot digest before selecting it. Check downstream unescape_str specialization independently of GPU definitions.
- [ ] #2 Account for host analysis, optimization, metadata, packaging and actual device work. Record stock comparison timing and output costs. This control cannot close an early handoff task.
<!-- AC:END -->
