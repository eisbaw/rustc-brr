---
id: TASK-113
title: >-
  Infer the entire lexer from resolved declarations before any host local type
  query
status: Done
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T04:41:00Z'
labels:
  - research
  - wave10
  - native
  - inference
dependencies:
  - TASK-112
priority: high
ordinal: 116000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-resolved extend the native declaration vocabulary across generated traits, associated types, lifetime binders, closures and generic function bodies. Derive answers on device, compare offline to TASK-112. Preserve TASK-067 query guards.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Match all 67 roots, selected traits, 2190 expression sites, capture modes, substitutions, MIR control flow, drops and borrow diagnostics with stock. Prove removal of external facts and forced host calls are detected. Execute the full selected graph after an edit and revert.
- [x] #2 Measure end-to-end from resolution through usable code against typed and matched CPU schedules including all preparation on GX10. Identify serial passes and time to first useful output. Do not equate this with importable metadata.
- [x] #3 Catch a callback panic after partial progress with unwind enabled and match stock mutations, order and exact drops. Abort or trap fails.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Infer all remaining generated derives and escape roots from QIN4 plus checked nonlocal declarations. Integrate with TASK-112. Compare all sites, targets, arguments, adjustments, capture slots, control flow, exact native bytes and linked behavior against separate typed and pristine runs. Test edit, revert, forced host providers, omitted external facts, conflicting borrows and unwind. Profile fixed and startup costs on GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 E-ea7f4eba H-f252be88. Native 74 bodies, 67 roots, 2190 expressions, 922 adjustments, eight captures and 12457 instructions agree in typed comparison. 417 call targets, 646 stock comparisons at both MIR phases. Full events and four panic catches agree on edit/revert, E0499 offsets 1035..1045. Negative provider and declaration controls passed. Single upload 800504 and terminal 131608. Serial schema 577 us and per-root serial inference 2910 us dominate the diagnostic trace. External inventory 313.12 ms once. No general NLL, arbitrary predicate, metadata or Cargo conclusion.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fresh process through private object resolved CUDA/CPU 361.0/35.7 ms and typed 368.2/55.1 ms. Warm CUDA/CPU resolved 4.75/1.13 ms and typed 1.72/0.88 ms. GPU is slower here.
<!-- SECTION:FINAL_SUMMARY:END -->
