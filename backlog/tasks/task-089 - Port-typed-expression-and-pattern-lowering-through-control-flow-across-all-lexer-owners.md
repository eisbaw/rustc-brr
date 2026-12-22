---
id: TASK-089
title: >-
  Port typed expression and pattern lowering through control flow across all
  lexer owners
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:37:00Z'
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
- [x] #1 Require the TESTING.md whole-module lowering comparison across all 74 owners. Compare stock call, branch, move, drop and cleanup behavior, not just syntax counts. Require both a redirected call and an altered branch to fail. Distinguish 124 HIR owners, 74 bodies, 67 roots and observed provider counts. Map built MIR separately from drop-elaborated MIR per body and justify missing records per TESTING.md.
- [x] #2 Measure one upload through completed lowered records on GX10. Show simultaneous activity across bodies and within a large root. Identify remaining divergences with exact owner, provider and position. Never substitute host MIR.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-c4cf5e30. Port typed expression, place, pattern and control flow using the QIN5 graph with one CUDA input, parallel blocks per body and parallel site operations. Compare per-body MIR effects on stock independently with -Zmir-include-spans=yes, retain and scope all divergences. Include matched CPU and negative controls. First execution priority is unescape_char including scan_escape.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pilot on GX10 runs/mir89-dcusx6y8 with -Zalways-encode-mir=yes on pristine metadata invocation for the MIR oracle only. 73 built dumps, all functions and closures. No built dump for EOF_CHAR. 74 ElaborateDrops outputs include a promoted constant under scan_escape. Do not equate them 1:1 with the 74 HIR bodies. Keep metadata-only and forced observations separate.

E-971bde29 pretest on independent stock THIR and MIR. All 417 stock THIR calls resolve via callee type or selected definition. Looking at resolved paths alone missed 49. Among 193 Call expressions, 31 construct a Result or Option. 59 cleanup blocks at each phase, no explicit drop terminator.

GX10 just lexer-mir exit 0 runs/lexer-mir-9dnu35c8 after resolving an ambiguous-ordinal mutation, implementing 660 top-down pattern checks and reconciling all 207 named reads. 74 bodies, 646 frontier comparisons per phase. Nine reachable unescape_char bodies passed all checks. Evidence attachment pending.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-aeb75b1c H-c4cf5e30 supported for the measured control and source-place comparisons after E-214fcaac differences and same-ordinal substitution fix. 74 bodies overlapped, 64 active lanes on scan_escape, 2190 expressions, all 417 calls. Per phase 646 next-event checks, 207 named reads, cleanup and absence of explicit drops. Five negative controls. One upload through three kernels and terminal transfer. 362 us vs 205 us fast CPU core. Does not establish every compiler temporary lifetime or general semantic equivalence.
<!-- SECTION:FINAL_SUMMARY:END -->
