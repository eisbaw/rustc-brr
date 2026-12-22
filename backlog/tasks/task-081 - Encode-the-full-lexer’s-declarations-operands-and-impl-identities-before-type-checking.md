---
id: TASK-081
title: >-
  Encode syntax and candidate declarations for the entire lexer before type
  checking
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:22:00Z'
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
- [ ] #3 Distinguish a public root function from pub(crate) using declaration data, even at identical spans. Require the independent E0603 control in E-d1957e55. Document any unimplemented visibility or reexport cases.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-b635f49b. Add versioned resolved declarations and complete edges to the pinned research fork. Compare against independent stock HIR, visibility, dependency, elision and negative provider probes. Time both prior input formats and this one with release GX10. Preserve QIN2 and QIN3.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-b635f49b. E-c35fcf59 counts 128 differing edge lists including 110 expressions in old QIN2 vs QIN3. There are 234 method calls, including both local and external chars targets. Distinguish without leaking typeck. E-d1957e55 shows that pub and pub(crate) only differ in the source hash for equal-length inputs. Include resolver visibility and module ancestry in the structural payload for actual export control. Retain the old fixture as a negative.
<!-- SECTION:NOTES:END -->
