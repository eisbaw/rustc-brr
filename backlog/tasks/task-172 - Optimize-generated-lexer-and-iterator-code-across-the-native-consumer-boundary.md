---
id: TASK-172
title: Optimize generated lexer and iterator code across the native consumer boundary
status: Done
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T13:52:00Z'
labels:
  - research
  - wave19
  - native
  - quality
dependencies:
  - TASK-167
priority: high
ordinal: 175000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-codegen. E-5a474322 and E-6ab7012f show over 3x runtime loss. Use sampled hot instructions to improve whole-call-graph inlining, iterator state and field access in native code with the same linker and runtime. Include both library and client code quality. No stronger unverified parameter attributes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare crossed stock and generated libraries and clients wherever ABI permits. Check changed inputs, non-ASCII, panic/drop, output, frame, text size, compile cost and scaled runtime. Keep startup and steady work distinct and report the 1.05 confidence gate. Report distinct call edges and call multiplicity separately.
- [x] #2 Separate isolated diagnostics from Cargo builds. Any program quality verdict requires at least ten balanced randomized pairs and bootstrap intervals per PRD. Three groups are screening only.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-19e909d6 F-bf6c8d86. Focus on the sampled RangeFrom, tokenize, filter and map adapters and private cursor helpers. Compare actual generated archives against stock without changing parameter attributes.

GX10 E-69883600 falsifies H-19e909d6. Ten randomized groups on the four-unit Cargo graph with original table and dispatch schedules. Matched CPU 391.807 ms and CUDA 404.698 ms, worker service 4.090 vs 19.648 ms. Inlining 70 sites increased consumer spill counter 131 to 313 and frame sum 8224 to 12880 bytes. Library private frame sum 198000 to 49936, advance_token 33840 to 1008, library text 49504 to 48876 bytes. No peak stack claim. Separate GNU-linked diagnostic named BL pairs/sites 249/350 to 224/322, text 292180 to 295868 bytes. Edit, Unicode, panic/drop, missing input and mixed output passed. First pilot stopped on too short an edit label, corrected before measurements.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reproduce with just graph-codegen. Scaled whole process including startup fell from 5.901458 to 4.900 ms, still 2.868x stock [2.850,2.887]. Empty startup proxy 1.525 ms GPU vs 0.883 stock. Both the generated caller and library contribute. GNU diagnostic top samples Iterator::next, RangeFrom::get and TokenKind::eq. Separate profiled build 22.896 ms of kernels in 505.291 ms overall, 10.328 ms in two unindexed Unicode stages. No measured CUDA build advantage.
<!-- SECTION:FINAL_SUMMARY:END -->
