---
id: TASK-162
title: Keep dependency, lexer and consumer code resident through the final CUDA link
status: To Do
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:06:00Z'
labels:
  - research
  - wave18
  - native
  - graph
  - linker
dependencies:
  - TASK-161
priority: high
ordinal: 165000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-resident. Move all four compilation requests into one CUDA context. Preserve per-build device storage and let the existing consumer linker select freshly generated dependency and lexer objects there. Remove archive re-upload of resident code. Keep stock-importable Cargo artifacts and disclose remaining CPU queries, metadata, packaging and any required copies. Compare the current PIE packet as a control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Trace one real four-unit build from original input through final AArch64 execution. Match the CPU worker and verify library selections and loader providers, cleanup and dependency edit behavior. Count every intermediate copy and distinguish storage resident across requests from a fully GPU compiler.
- [ ] #2 Bind device handles to the build, inputs and selected Cargo imports. Reject cross-build, expired or changed handles before publication. Verify release after failure, independent target reuse and a clean retry. Measure the real time and bytes saved or identify the exact unresolved admission.
- [ ] #3 Verify exact Unicode and lexer archive members and the consumer constant value. Release after completion or cancellation, protecting delayed consumers. Worker restart with a consumer-only edit must use explicit verified and timed rehydration from current-target Cargo artifacts or fail closed. No archive rehydration on clean trials.
<!-- AC:END -->
