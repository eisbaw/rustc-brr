---
id: TASK-040
title: Specialize and emit a complete generic dependency on the GPU
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - mono
  - generics
dependencies:
  - TASK-039
priority: high
ordinal: 40000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/whole-instances to move reachable-instance discovery and specialization onto the GPU for the full unicode-xid dependency of the frozen compiler package. Include closure environments, generic substitutions, symbols, statics, direct calls and shims as needed. Carry required semantic facts and templates as indices. Isolate remaining host collection and metadata costs. A host-supplied list of already specialized bodies cannot demonstrate device instantiation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Match the generated inventory against an independent pinned rustc mono dump for the same roots, including at least one real generic instantiation and a multi-instantiation fixture. Require failure on a missing instance and forbid LLVM body fallback.
- [ ] #2 Verify every scalar against the original predicates and verify native symbols reach the client. Record root and reachable counts, remaining CPU queries, code size, quality and full compilation times on GX10 in Hyp.
- [ ] #3 Inventory stock and matched materialized roots plus pre-inline generic sites under the pinned release policy first. Both unicode-xid 0.2.6 methods carry explicit inline attributes. Account for caller-owned copies and prove execution of both GPU predicates. If binary_search_by leaves no real generic instance, use an additional pinned generic dependency or matched materialization diagnostic for specialization. Keep the two frozen libraries mandatory. An inlined CPU-only consumer or data-only archive must fail coverage.
<!-- AC:END -->
