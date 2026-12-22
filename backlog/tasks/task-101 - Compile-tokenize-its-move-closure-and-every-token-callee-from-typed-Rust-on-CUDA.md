---
id: TASK-101
title: >-
  Compile tokenize, its move closure and every token callee from typed Rust on
  CUDA
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T02:46:00Z'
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
- [ ] #1 On GX10 execute the independent stock differential in TESTING.md including interleaved calls, exhaustion, the semantic closure edit, rejection and separate execution traps. Verify the reached graph against stock and expose any remaining host code.
- [ ] #2 Compare identical CPU and CUDA inputs, objects and diagnostics. Verify one upload and final return, names, time and memory, then try the whole library and report uncovered owners.
- [ ] #3 Verify a moved slice capture, mutable closure state and opaque lifetime against stock. Include rejection of a client retaining the stock iterator beyond its input.
<!-- AC:END -->
