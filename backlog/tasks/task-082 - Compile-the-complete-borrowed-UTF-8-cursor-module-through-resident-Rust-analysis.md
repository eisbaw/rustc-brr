---
id: TASK-082
title: >-
  Compile the complete borrowed UTF-8 cursor module through resident Rust
  analysis
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:57:00Z'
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
- [x] #1 Execute all seven methods and check the constant, with the TESTING.md cursor inputs against independent pristine Rust. Verify method identity by renaming and a decoy, reject an incompatible reborrow and a conditional move, and show CPU and device agree. Explicitly identify any adapter and any library calls.
- [x] #2 Require separate resolved and typed receipts from one upload through completed code. Compare types, selections, substitutions, adjustments, loans and CFG with stock, attributing host supplies explicitly. Report time including prep, active roots and the new earliest rejection on the unchanged full lexer. A reduced module cannot close TASK-067 or TASK-068.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use H-727c2d5f with unchanged module projection E-ae96f3ed. Select external declarations by receiver, generate real native cursor code and use a separate caller adapter for measurement. Compare stock MIR and THIR to both resident compiler paths and probe invalid moves and loans. Record the full lexer refusal separately.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-727c2d5f supported for the unchanged release cursor module. E-23be38d7 GX10 both cuts match all seven methods and constant via explicit private ABI, ordinary stock oracle and inline UTF-8. 8 active roots on module. 67 on full lexer, 66/74 bodies refused starting at fmt. Resolved warm 160.300 µs vs CPU 3.472. Typed 162.716 vs 3.488, prep charges both projections. E-3286aff6 three review failures, E-b8c105bf correct x2, whole-vs-field E0502 and paired frame identity. General lifetime checks and full library remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
