---
id: TASK-149
title: Resolve the remaining original instance and ABI differences
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T10:02:00Z'
labels:
  - research
  - wave16
  - native
  - metadata
  - parity
dependencies:
  - TASK-120
  - TASK-145
priority: high
ordinal: 152000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-inline. Match the pinned rustc cross-crate inlining and simplification rules with resident CUDA transformations over original exports. Reconcile the complete definition and metadata inventories from TASK-114 and both client key sets from E-005e1736. Resolve TASK-067 and TASK-115 gaps without changing the controls.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Trace each extra local and downstream specialization and each missing or additional reachable metadata row. Compare full substitutions, call differences, opaque capture, CTFE, allocation and panic obligations. Keep stock answers diagnostic only and keep host synthesis traps.
- [x] #2 Run both policies on original and edited source, native CPU and GPU. Preserve all original clients, invalid borrow and wrong-parent controls. Require exact specialization keys before closing TASK-067. Time any new device passes and client code quality.
- [x] #3 Independently compare all 26 extra lexer and 39 other keys, exact substitutions, standalone and combined metadata inventories. Keep TASK-067 and TASK-115 open until their own remaining type, loan, CFG, CTFE and ABI criteria pass.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Device code currently makes each unwind pass through an empty resume block. The pinned Rust cost_checker charges 50 for a cleanup and 45 for resume. Check GPU simplification of empty cleanups and redundant blocks first and measure the remaining cross-crate specialization and metadata row differences. Keep earlier LRM1 paths unchanged.

GX10 E-e38d1fa5 supports H-0986a23b. Both source variants, both policies, both schedules preserve stock parents, caller output, panic and rejection controls. 26 empty resume blocks removed, 130 calls, 1280 blocks. GPU 53.952–58.496 us for this pass. 65 extra instance keys drop to 43 (7 lexer and 36 others). Direct calls touching the lexer still differ. The standalone 5262 row identities match. Combined lacks 34 deduced_param_attrs rows out of 5503. No payload claim. TASK-067 and TASK-115 stay open. AC1 needs payload, obligation, original loan, CTFE and residual specialization work. See candidates/lexer-inline.
<!-- SECTION:NOTES:END -->
