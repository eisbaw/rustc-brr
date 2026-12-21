---
id: TASK-068
title: Compare a typed HIR entry through native borrow checking and code generation
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T21:00:00Z'
labels:
  - wave5
  - research
  - native
  - mir
dependencies:
  - TASK-066
priority: high
ordinal: 71000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/typed-analysis for an independent boundary. Keep host inference explicit. Start before MIR creation and build the full native path through region solving, drop checking, optimization and ELF with per-body and intra-CFG parallelism. Use the same inputs and control protocol as the resolved HIR candidate for later comparison. Measure mechanical host rmeta encoding from completed device facts including exported MIR for codegen and CTFE, opaque types and allocation closure. A tripwire must reject host reanalysis after handoff. Distinguish this from native on-device metadata encoding. Attribute inferred substitutions to the host and verify instances at output.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use the same lexer, downstream client and invalid lifetime example. Reject prebuilt local MIR and loan answers. Compare diagnostics, native execution and active definitions.
- [ ] #2 Include upstream host type checking and all crossing costs. Use the same jobs and CPU controls defined in TESTING.md and record time, memory, queues, output quality and remaining coverage.
<!-- AC:END -->
