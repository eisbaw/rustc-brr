---
id: TASK-088
title: >-
  Project typed syntax and declaration identities for a whole lexer in one rustc
  session
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:22:00Z'
labels:
  - research
  - wave7
  - native
  - frontend
dependencies:
  - TASK-085
priority: high
ordinal: 91000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/typed-declarations. Replace the paired projection of E-23be38d7 with one opt-in typed image. Carry structural edges, captures, written patterns, external declarations, selected call identities, generic arguments, overloaded adjustments and relevant binding and region data for the original lexer. Keep the resolved image separately usable. Apply TESTING.md with a Nix Just recipe.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Match the complete frozen lexer inventory, typed facts and dependencies with the existing paired inputs and independent stock oracle. Explain additions and reject a stale or omitted capture. Force forbidden local MIR and THIR providers and require absence of output. Use structural type and argument IDs, selected field and call identities, binding modes and indexed capture projections, use kinds and types. Lexical scopes are allowed. Solved loans and drops are forbidden.
- [x] #2 Profile projection time and bytes on GX10 under both policies. Confirm the exact host query boundary, report errors, and leave all local lowering and loan decisions to the resident compiler.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-554dea48. Extend the fork projection in one guarded session. Resolve structural types with explicit indices, project ordered captures, bindings and selected fields and methods, compare stock and paired images from the same input paths, and audit forbidden local providers.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-9cc47a47 H-554dea48 supported at 8cbb4f83. Compiler now emits one typed and structural image. 74 bodies, 67 roots, 124 owners, all 2190 HIR expressions and 4746 edges. 2159 common stock adjusted types, 8 captures across 7 closures and separate field probe. Dynamic Debug projection added after initial rejection. Corrected the comparison of unique immutable captures per pinned rustc_mir_build. Four capture and provider controls rejected. Median 57.303 versus 90.403 ms combined process. Host projection only.
<!-- SECTION:FINAL_SUMMARY:END -->
