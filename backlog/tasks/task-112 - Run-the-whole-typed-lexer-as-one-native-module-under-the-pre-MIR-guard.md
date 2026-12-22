---
id: TASK-112
title: Run the whole typed lexer as one native module under the pre-MIR guard
status: Done
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T04:30:00Z'
labels:
  - research
  - wave10
  - native
  - typed
  - journey
dependencies:
  - TASK-110
  - TASK-111
priority: high
ordinal: 115000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build candidates/lexer-module by combining the generated, escape and iterator graphs into one guarded native pipeline. Preserve original item identities across independent queues. Address TASK-068 semantics and the full library section of TESTING.md. Never add coverage across separate runs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 All 74 bodies in one input, matched 417 calls, lexical and solved loan facts, drop elaboration, unwind paths and native instance inventory. Validate object membership and linked execution through a multi-API client and reject a crossed identity, missing root and invalid loan.
- [x] #2 Record the single-submit CUDA profile, bytes, host type cost and matched CPU wall. Keep stock ABI, metadata and delivery obligations in TASK-068 open until genuinely verified.
- [x] #3 Catch a callback panic after partial progress with unwind enabled and match stock mutations, order and exact drops. Abort or trap fails.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Share QIN5, resident lowering and one native ELF across iterator, callback and generated bodies. Check direct loan liveness with CFG edges, compare stock solved facts and account for compiler-created reborrows explicitly. Produce AArch64 call frame information and cross nested callbacks under panic=unwind. Exercise a combined linked client with mutation, Drop and catch_unwind, negative identities, missing dependency, invalid loan and profile costs on GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-6abd4f09 supported by E-f64ac93a and E-d544814b. One guarded QIN5 module on GX10 covered 74 bodies, 417 calls including cleanup propagation, 71 functions and 3 compile-time bodies. One upload/result, 14 kernels. Stock 2159 lexical scopes, 73 MIR dumps per phase, 59 resume blocks to 417 direct unwinds. Diagnostic CPU and CUDA solver from stock liveness and outlives constraints matched 3090 inferred point sets and 310 loan records, separately from compilation. Resident direct liveness rejected E0502 and E0499 at stock locations. Missing, stale, crossed identity and forced query refusals passed. Four partial-progress callback panics caught with stock payload, mutations and drops. QA and architecture GO after validation parallelization. Nix just e2e passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 whole typed native private object in 1.723 ms warm, down from 2.436 ms, CPU 0.882 ms. Projection process 56.35 ms. Full solved-region constraint generation, invalidation handling, arbitrary internal panics, stock ABI, metadata and downstream generics remain outside this proof. TASK-068 still open.
<!-- SECTION:FINAL_SUMMARY:END -->
