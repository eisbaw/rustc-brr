---
id: TASK-192
title: Harden comparison of edited lexer token streams by fixture name
status: Done
assignee: []
created_date: '2026-12-22T21:10:00Z'
updated_date: '2026-12-22T21:16:00Z'
labels:
  - hardening
  - lexer
dependencies: []
priority: low
ordinal: 195000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In lexer-streams, compare the mutation results by fixture name. The Rust probe checks all tokens, but the edit summary uses only the first two output lines. Keep changes to the self-hosted source separate from punctuation and number effects.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Reject missing or duplicate fixture names. Reordering the five reports must not change the edit result.
- [x] #2 Require the two intended fixture changes by name and record the self-hosted stream delta separately. Replay the two archived measurements.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
7fc18fa3. Nix test_reports.py replayed 69p_23cr, parallel-p3y2saug and iterator-source-lguvy6mm. All 120 permutations each, dropped/duplicated fixture and absent or unintended changes checked. Source token count deltas +6 / +6 / +14 reported outside fixed fixture effects. Fresh GX10 result E-9f5490ef records all 35 bin deltas. just e2e passed. QA and architecture GO.
<!-- SECTION:NOTES:END -->
