---
id: TASK-194
title: Measure mapped ingress and publication across simultaneous GPU compiler graphs
status: Done
assignee: []
created_date: '2026-12-22T23:48:00Z'
updated_date: '2026-12-22T23:53:00Z'
labels:
  - research
  - native
  - parallel
dependencies: []
priority: high
ordinal: 197000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-afbfc786 shows that late uploads overlap earlier completed builds in both warm eight-graph traces. Test independent mapped transfers in candidates/graph-mapped with the same four raw crates, controls and admission limits as TASK-186.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Confirm every GPU input and output boundary and all original compile nodes by graph, inspect launch spread and actual overlap, verify byte-identical products and invalid inputs with valid siblings.
- [x] #2 Compare through executable publication on GX10 with paired prior GPU and matched CPU for one and eight targets. Separate startup, teardown and Cargo. Record a negative result if blocked.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
633cafd2 H-5fac4eb0 E-5dee7f37. GX10 just graph-mapped verified both schedules using identical compiler objects, 50 compiler kernels inside each graph, 64 execution checks and 576 guarded source opens. The negative sibling probe caught a missing LEXER_REGISTER_ABI build setting in the first attempt. After repair both warm traces completed all eight loads before first delivery. Paired GPU elapsed 0.734 at eight and 0.994 single. Separate warm CPU vs GPU ms 1.166 vs 2.794 at eight, 0.972 vs 1.383 single. Cold through publication 5.289 vs 267.368 and 3.500 vs 252.191. Full controls and teardown in Hyp. Performance win vs earlier GPU schedule only. Private ABI and no Rust metadata or Cargo replacement.
<!-- SECTION:NOTES:END -->
