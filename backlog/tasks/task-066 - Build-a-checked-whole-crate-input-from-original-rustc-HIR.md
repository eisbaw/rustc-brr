---
id: TASK-066
title: Build a checked whole-crate input from original rustc HIR
status: To Do
assignee: []
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-21T21:00:00Z'
labels:
  - wave5
  - research
  - rustc
  - hir
dependencies:
  - TASK-064
priority: high
ordinal: 69000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/query-input. Add an opt-in entry in the fork before full_analysis. Identify earlier forced queries. Export resolved declarations, impls, dependency facts, body roots and scopes by index directly from the compiler. This internal design can change with the native port.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Make host requests outside the declared boundary fatal. Deliberately ask for one body from the host, swap crate IDs and remove one root. Require a rejected build with no substitute output.
- [ ] #2 Match parent closures, constants, declared parameters, explicit arguments and spans in resolved syntax against the stock owner inventory for rustc_lexer plus a generic fixture. Exclude inferred substitutions, precomputed local type-check, MIR and loan answers. Measure preparation and transfer times and bytes.
<!-- AC:END -->
