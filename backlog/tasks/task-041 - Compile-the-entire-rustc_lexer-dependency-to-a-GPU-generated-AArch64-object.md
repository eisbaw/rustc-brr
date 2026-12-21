---
id: TASK-041
title: Compile the entire rustc_lexer dependency to a GPU-generated AArch64 object
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - abi
  - lexer
dependencies:
  - TASK-040
priority: high
ordinal: 41000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The frozen compiler inventory has 74 rustc_lexer MIR bodies. Use candidates/whole-lexer for enums, variant layouts, string and iterator code, multi-target branches and external library calls, plus any required cleanup, panic and debug formatting paths. Preserve the frozen release settings and native library contract. Handle every collected definition across CGUs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile the unchanged registry dependency and account for all mono items, symbols, constant data and unresolved runtime imports. Reject missing relocations or fallback. Demonstrate with matched rustc and an independently linked CPU client.
- [ ] #2 Compare token streams, lengths, escapes, Unicode and malformed inputs with stock, including panic behavior and linked call sites. Prove a wrong result is caught and record GX10 costs and residual CPU stages in Hyp.
- [ ] #3 Demonstrate the TASK-039 unwind contract for all emitted definitions, imported calls and any panic paths under the frozen release settings. If any call can unwind, preserve unwinding through the generated frames and test behavior with a caller that catches it.
<!-- AC:END -->
