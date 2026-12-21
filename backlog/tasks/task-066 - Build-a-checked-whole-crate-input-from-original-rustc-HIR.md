---
id: TASK-066
title: Build a checked whole-crate input from original rustc HIR
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-21T22:47:00Z'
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
- [x] #1 Make host requests outside the declared boundary fatal. Deliberately ask for one body from the host, swap crate IDs and remove one root. Require a rejected build with no substitute output.
- [x] #2 Match parent closures, constants, declared parameters, explicit arguments and spans in resolved syntax against the stock owner inventory for rustc_lexer plus a generic fixture. Exclude inferred substitutions, precomputed local type-check, MIR and loan answers. Measure preparation and transfer times and bytes.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-8b7f1438. Build opt-in pre-analysis HIR export in the pinned fork and compare both owner inventories on GX10. Record data residency boundary, invalid-input checks and measured preparation/upload separately.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fork 5ad67ef59 and candidates/query-input. GX10 just query-input E-b350ea6b. Normalized stock trees matched for 9 generic and 74 lexer bodies. Independent span projections checked 92 and 3638. Missing body, swapped crate and host typeck_root refused with no substitute output. Device refused a stale crate ID. Lexer preparation 6.022 ms median, 493691 bytes, warm transfer 10.080 us. No local semantic answers or metadata. This diagnostic projection needs more operand roles, field data, binding modes and dependency facts for compilation.
<!-- SECTION:FINAL_SUMMARY:END -->
