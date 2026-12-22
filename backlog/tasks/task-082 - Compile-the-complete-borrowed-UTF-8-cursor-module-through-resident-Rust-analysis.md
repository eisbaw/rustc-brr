---
id: TASK-082
title: >-
  Compile the complete borrowed UTF-8 cursor module through resident Rust
  analysis
status: To Do
assignee: []
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:13:00Z'
labels:
  - research
  - wave6
  - native
  - analysis
  - mir
dependencies:
  - TASK-081
priority: high
ordinal: 85000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/borrowed-aggregates with the unchanged release cursor.rs as a complete module inside a test crate. Port indexed method selection, aggregate construction, field projections, iterator state, match and Try branches, mutable reborrows and cleanup together through AArch64. Include nth_char and bump, which account for 82 calls across rejected roots in E-d61477b9. Compare host-typed and resolved inputs. Preserve refusal when unsupported instead of substituting CPU implementations.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Execute all seven methods and check the constant, with the TESTING.md cursor inputs against independent pristine Rust. Verify method identity by renaming and a decoy, reject an incompatible reborrow and a conditional move, and show CPU and device agree. Explicitly identify any adapter and any library calls.
- [ ] #2 Require separate resolved and typed receipts from one upload through completed code. Compare types, selections, substitutions, adjustments, loans and CFG with stock, attributing host supplies explicitly. Report time including prep, active roots and the new earliest rejection on the unchanged full lexer. A reduced module cannot close TASK-067 or TASK-068.
<!-- AC:END -->
