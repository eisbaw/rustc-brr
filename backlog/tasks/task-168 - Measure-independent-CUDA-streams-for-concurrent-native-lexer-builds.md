---
id: TASK-168
title: Measure independent CUDA streams for concurrent native lexer builds
status: Done
assignee: []
created_date: '2026-12-22T11:47:00Z'
updated_date: '2026-12-22T11:55:00Z'
labels:
  - research
  - wave18
  - native
  - parallel
  - profiling
dependencies:
  - TASK-163
priority: high
ordinal: 171000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-32159d18 shows every lexer launch on stream 7 despite four worker threads. Use candidates/graph-streams with CUDA per-thread default streams across full pipelines. Keep the existing shared-stream variant as a control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare eight fresh Cargo targets on GX10 against serial GPU, shared-stream GPU, matched CPU and stock at fixed cores. Measure overlap by unit from correlated launches and actual device start/end.
- [x] #2 Check heterogeneous controls and rejected sibling isolation. Record any remaining serialization or cold regression in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-50c6bca3 F-7d2538fd. Compare legacy and per-thread streams within a single randomized run using the same source, fork and compiler flags otherwise.

GX10 pinned release with per-thread CUDA defaults over both translation units E-559b64c7 D-3bd077e4 falsifies H-50c6bca3. Across eight fresh targets, four streams overlap lexer kernels 13.255 ms (peak 4) vs shared stream 7 with no lexer overlap. Lexer union falls 70.169 to 55.158 ms, all kernels 125.133 to 107.082 ms. Device copies 13,800,368 bytes and 0.394 ms union excluding mapped access. Cold 994.5 ms vs stock 742.5. Warm medians stock/CPU/serial GPU/shared GPU/per-thread GPU 780.188/622.806/639.990/636.320/643.151 ms. Heterogeneous controls, one rejected sibling, seven good and swapped archive checks all passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Four concurrent lexer streams are verified. No demonstrated warm wall gain against matched CPU or shared-stream CUDA. Leave per-thread workers opt-in via just graph-streams.
<!-- SECTION:FINAL_SUMMARY:END -->
