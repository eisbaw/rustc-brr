---
id: TASK-192
title: Harden comparison of edited lexer token streams by fixture name
status: To Do
assignee: []
created_date: '2026-12-22T21:10:00Z'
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
- [ ] #1 Reject missing or duplicate fixture names. Reordering the five reports must not change the edit result.
- [ ] #2 Require the two intended fixture changes by name and record the self-hosted stream delta separately. Replay the two archived measurements.
<!-- AC:END -->
