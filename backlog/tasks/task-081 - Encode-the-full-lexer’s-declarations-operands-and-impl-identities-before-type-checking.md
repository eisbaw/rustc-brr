---
id: TASK-081
title: >-
  Encode syntax and candidate declarations for the entire lexer before type
  checking
status: To Do
assignee: []
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:13:00Z'
labels:
  - research
  - wave6
  - native
  - analysis
  - frontend
dependencies:
  - TASK-078
priority: high
ordinal: 84000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/resolved-declarations. Generate structural, crate-qualified syntax, written types, paths, impl candidates, patterns and binding inputs from the pinned fork. Keep selected methods, inferred adjustments, field indices and substitutions confined to the typed comparison or device output. Walk every declaration and body in the pinned lexer. Make missing semantic payloads observable. Preserve independent stock comparisons and disposable, version-specific formats.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare owner, closure, operand order, written fields, variants and resolved paths across 74 bodies and 67 roots against independent stock HIR. Check external candidate declarations and dependency fingerprint. Reject a switched candidate declaration or elision and a deliberately forced local typeck before publication on the resolved path.
- [ ] #2 Compare matched release input sizes, pack, upload and process latency against QIN2/QIN3. Profile query ownership through the handoff. Report exactly which decisions remain on CPU. No local MIR, inferred answers on the resolved path or capture replay.
<!-- AC:END -->
