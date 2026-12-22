---
id: TASK-119
title: Derive and compare actual loan flow on the native module CFG
status: To Do
assignee: []
created_date: '2026-12-22T05:22:00Z'
labels:
  - research
  - wave11
  - native
  - regions
dependencies:
  - TASK-116
priority: high
ordinal: 122000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-loans to extend the resident direct-local checker from region membership to active loan sets. Port issuance, place overlap, reborrow, kills and invalidation from the fork. Reconstruct the switch edges missing in E-fda72271 on the same CFG. Preserve both input boundaries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 For the pinned module align every switch outcome and executable CFG location after normalization. Compare loans at matched points against pristine rustc, including reborrow, branch and loop cases. Record unmatched facts and leave parity open for any mismatch. Count unmatched locations both ways. Redirect a successor and omit a kill in offline controls, both must fail.
- [ ] #2 Generate constraints and solve on the device in the same submission. No stock facts in production. Verify E0499 and E0502 spans and one valid early loan end. Profile both boundaries and controls on GX10. Require the original invalid lifetime fixture in both policies. Code 95 is unsupported.
<!-- AC:END -->
