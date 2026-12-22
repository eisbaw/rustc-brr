---
id: TASK-094
title: Parallelize graph traversal and fragment layout inside the typed CUDA compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T01:59:00Z'
labels:
  - research
  - wave8
  - performance
  - native
dependencies:
  - TASK-092
priority: high
ordinal: 97000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-parallel replace the sequential walks over PCs and requests and serial per-body layout in lexer-native. Preserve the baseline. Use the full first execution proof in TESTING.md. Measure any remaining sequential bottleneck including ownership and instruction selection. A negative timing is a valid result.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare trusted inputs and mutations on CPU and CUDA. Match complete native outputs and guards for both source versions. Check edge and reachable instruction equivalence if scheduling changes layout.
- [x] #2 Measure warmed and cold GX10 repetitions in randomized order against both baselines. Show kernel distribution, upload and publication and justify what became parallel. Report setup and host costs.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-ad651736. Preserve native ABI and emitted bytes. Compare per-body parallel staging, indexing, layout and validation to the existing nine-body proof. Shuffled CPU and GPU controls, both source variants, 3 process pairs, 11 measured repeats. Predict >2× region only. Keep the CPU and Cargo gaps explicit.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-be3eaed5 supports H-ad651736. Paired medians 5.54× and 5.55× faster than baseline GPU on original and edited source, same bytes and E0499 span, all nine native traps each, independent order differential, sanitized. 595 µs warm still slower than baseline single CPU 341 and new CPU 441. One-shot GPU 302 ms plus 58 ms host projection original. CPU inference, limited ABI and generated-code quality unchanged. Maximum packed slots 4095 including module adjustments, 64 local calls, 32 explicit loans per body. Only final object per repeated process checked.
<!-- SECTION:FINAL_SUMMARY:END -->
