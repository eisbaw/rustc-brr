---
id: TASK-149
title: Resolve the remaining original instance and ABI differences
status: To Do
assignee: []
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T09:28:00Z'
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
- [ ] #2 Run both policies on original and edited source, native CPU and GPU. Preserve all original clients, invalid borrow and wrong-parent controls. Require exact specialization keys before closing TASK-067. Time any new device passes and client code quality.
- [ ] #3 Independently compare all 26 extra lexer and 39 other keys, exact substitutions, standalone and combined metadata inventories. Keep TASK-067 and TASK-115 open until their own remaining type, loan, CFG, CTFE and ABI criteria pass.
<!-- AC:END -->
