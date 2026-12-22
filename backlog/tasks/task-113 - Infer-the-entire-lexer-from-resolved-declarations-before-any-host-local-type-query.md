---
id: TASK-113
title: >-
  Infer the entire lexer from resolved declarations before any host local type
  query
status: To Do
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T03:43:00Z'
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
- [ ] #1 Match all 67 roots, selected traits, 2190 expression sites, capture modes, substitutions, MIR control flow, drops and borrow diagnostics with stock. Prove removal of external facts and forced host calls are detected. Execute the full selected graph after an edit and revert.
- [ ] #2 Measure end-to-end from resolution through usable code against typed and matched CPU schedules including all preparation on GX10. Identify serial passes and time to first useful output. Do not equate this with importable metadata.
- [ ] #3 Catch a callback panic after partial progress with unwind enabled and match stock mutations, order and exact drops. Abort or trap fails.
<!-- AC:END -->
