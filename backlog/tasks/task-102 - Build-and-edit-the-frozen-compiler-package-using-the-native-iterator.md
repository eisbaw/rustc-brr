---
id: TASK-102
title: Build and edit the frozen compiler package using the native iterator
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:03:00Z'
labels:
  - research
  - wave9
  - journey
  - cargo
dependencies:
  - TASK-101
priority: high
ordinal: 105000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-cargo connect the iterator object to stock metadata and the real frozen program through a checked wrapper. Keep the experiment in isolated targets. This is the stock-client milestone for TASK-068 and TASK-069. A restricted archive cannot establish full library coverage.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Use the frozen compiler and separate disposable API edit journeys in TESTING.md. Check provenance of both entries, traps, stale substitutions, invalid lifetime, no-op and repair. Report every CPU stage and library limitation.
- [x] #2 Screen stock, disabled, CPU mirror and CUDA end to end on GX10. Include startup, physical counts, sizes and runtime. Recompute the latency budget and show which work could affect the 2× and 1.05 gates.
- [x] #3 Verify frozen release flags, 16 codegen units, default unwind, empty Rust flags and eight jobs. Expose unsupported panic paths. Expect one native request on clean or lexer edits and none for BIAS or unchanged rebuilds.
- [x] #4 Repeat the closure edit and revert in an isolated Cargo path copy. Require fresh dispatch, changed executed result, changed native text beyond nonce and clean stock equivalence. Trap constructor and closure in independent copies of the frozen executable. A stock client outliving its input must fail against both metadata sources.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use H-81c216fd-ef4d-4a45-a9b5-d045937d2b91 to exercise the exact release workload with typed QIN5 iterator delivery through an explicit host ABI shim. Profile cold and retained worker lifetimes. Check original, BIAS, semantic edit, client lifetime, visibility and repair.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-837e1995. Both typed iterator entries run from the 29-definition object under pristine Cargo, 26 physical requests with correct freshness. E-6e791c70 six new schedule replays, E-7589e66b sampled instructions. No speed win. Cold 806 vs stock 359 ms and shared 482 vs 382. Program 9.30 vs 1.84 ms. Host adapter and subset library only. Original full-library gates stay open.
<!-- SECTION:FINAL_SUMMARY:END -->
