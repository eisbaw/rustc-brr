---
id: TASK-089
title: >-
  Port typed expression and pattern lowering through control flow across all
  lexer owners
status: To Do
assignee: []
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:11:00Z'
labels:
  - research
  - wave7
  - native
  - mir
dependencies:
  - TASK-088
priority: high
ordinal: 92000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-mir. Adapt the pinned rustc_mir_build THIR mirroring, match tree and builder as one indexed GPU region for generated impls, closures and real source bodies together. Consume the single typed image. Make actual values and places feed the control-flow graph. Compare the same algorithm on CPU. Keep the full lexer and failure records even on incomplete coverage.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Require the TESTING.md whole-module lowering comparison across all 74 owners. Compare stock call, branch, move, drop and cleanup behavior, not just syntax counts. Require both a redirected call and an altered branch to fail. Distinguish 124 HIR owners, 74 bodies, 67 roots and observed provider counts. Map built MIR separately from drop-elaborated MIR per body and justify missing records per TESTING.md.
- [ ] #2 Measure one upload through completed lowered records on GX10. Show simultaneous activity across bodies and within a large root. Identify remaining divergences with exact owner, provider and position. Never substitute host MIR.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pilot on GX10 runs/mir89-dcusx6y8 with -Zalways-encode-mir=yes on pristine metadata invocation for the MIR oracle only. 73 built dumps, all functions and closures. No built dump for EOF_CHAR. 74 ElaborateDrops outputs include a promoted constant under scan_escape. Do not equate them 1:1 with the 74 HIR bodies. Keep metadata-only and forced observations separate.
<!-- SECTION:NOTES:END -->
