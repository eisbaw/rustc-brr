---
id: TASK-125
title: >-
  Generate rustc place identities and executable location maps for the entire
  lexer
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T07:03:00Z'
labels:
  - research
  - wave12
  - native
  - mir
dependencies:
  - TASK-122
priority: high
ordinal: 128000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-places for the common native representation needed by TASK-119 and TASK-120. Lower both HIR policies to explicit indexed places and events in the resident submission, with field, dereference, variant, borrow, guard and capture identity. Map source sites, assignments, locals, control edges, cleanup and storage lifetime to pristine pre-optimization MIR offline. Match actual dataflow and successors, including many-to-one normalization. Keep stock facts out of the compiler. This is a prerequisite for the original loan and MIR identity checks. Leave the old control and production compiler separate until verified.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Account for all 73 executable owners plus separate constant evaluation. Reconcile all 6054 original reference points, raw unmatched instructions both ways and 77 repeated origins. Define and verify silent transitions, distinguish equal-span projections and guard siblings. Mutate a field and swap two same-kind borrow origins while preserving counts. Require rejection.
- [x] #2 Check CPU and CUDA mapped places and events under both input policies, including assignments, reference and reborrow lifetimes. The 77 count denotes excess occurrences among repeated origin keys. Account for each unmatched point by verified normalization or a recorded mismatch. Report GX10 time, memory, packet size and output effects. Use the resulting map for full active set checks under TASK-119.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Start with resident event identities, expanded native loan origins and real reachable successor tables. Distinguish reborrows, capture slots, guard siblings and derive arms by structural evidence. Independently compare every available stock location, retaining unmatched instructions in both directions.

H-11e9e7df, E-c9004e9b then E-d45d2ab8. The resolved shared receiver needed a real reborrow. The formatter no longer propagates through a terminal trap. 23/19 CUDA kernels emit LPB1 and LPL1 from HIR. 11399 reachable instructions include four for the EOF scalar. All 6054 original reference points and 597 in edits mapped, including storage, locals, assignments, closure/guard and reborrow identities. Missing ordered dereference caught in review and repaired. Guards split into four synthetic retirements. See candidates/lexer-places/README.md for the precise normalized observation boundary and raw mismatches.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Normalized loan observation and location coverage met on both policies with raw unmatched counts retained. Original and ten edits passed, including 16 writes, 77 repeated references and lifetime, field, origin, dereference and omitted kill controls. 4,071,992 byte instrumented terminal, identical code. GPU slower than CPU. No claim for general MIR equivalence.
<!-- SECTION:FINAL_SUMMARY:END -->
