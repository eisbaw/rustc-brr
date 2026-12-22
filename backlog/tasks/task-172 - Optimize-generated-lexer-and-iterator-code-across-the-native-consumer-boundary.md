---
id: TASK-172
title: Optimize generated lexer and iterator code across the native consumer boundary
status: To Do
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T12:33:00Z'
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
- [ ] #1 Compare crossed stock and generated libraries and clients wherever ABI permits. Check changed inputs, non-ASCII, panic/drop, output, frame, text size, compile cost and scaled runtime. Keep startup and steady work distinct and report the 1.05 confidence gate. Report distinct call edges and call multiplicity separately.
- [ ] #2 Separate isolated diagnostics from Cargo builds. Any program quality verdict requires at least ten balanced randomized pairs and bootstrap intervals per PRD. Three groups are screening only.
<!-- AC:END -->
