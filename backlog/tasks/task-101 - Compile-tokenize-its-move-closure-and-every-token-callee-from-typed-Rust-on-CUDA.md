---
id: TASK-101
title: >-
  Compile tokenize, its move closure and every token callee from typed Rust on
  CUDA
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T02:55:00Z'
labels:
  - research
  - wave9
  - native
  - closures
dependencies:
  - TASK-099
priority: high
ordinal: 104000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-iterator compile the actual typed iterator graph into one AArch64 object with constructor and closure entries. Use the existing checked lexer lowering and one device-resident compilation. Start from complete real input. Keep any host representation adapter free of iteration logic.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 On GX10 execute the independent stock differential in TESTING.md including interleaved calls, exhaustion, the semantic closure edit, rejection and separate execution traps. Verify the reached graph against stock and expose any remaining host code.
- [x] #2 Compare identical CPU and CUDA inputs, objects and diagnostics. Verify one upload and final return, names, time and memory, then try the whole library and report uncovered owners.
- [x] #3 Verify a moved slice capture, mutable closure state and opaque lifetime against stock. Include rejection of a client retaining the stock iterator beyond its input.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-b7f139a2. Run the existing typed lexer with both iterator entries and native cursor and token bodies together. Test interleaved state, closure early termination at one remaining byte, emitted code and stock lifetime diagnostics. Measure on GX10.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-9447bb7c. 29 callable definitions plus constant 9, two emitted public C entries. Stock-invalid bound and escaped client rejected. Alternating 12 streams emitted 65 tokens then 60 after a closure edit and 65 with original hashes on revert. One upload, ten kernels and one final return. 1.273 ms warm CUDA vs 0.653 ms CPU. Whole library rejects owner 129, 44 other bodies not emitted. Host capture and inference, private ABI only.
<!-- SECTION:FINAL_SUMMARY:END -->
