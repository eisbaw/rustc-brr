---
id: TASK-142
title: Publish original device MIR into an isolated stock Rust import
status: To Do
assignee: []
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T08:41:00Z'
labels:
  - research
  - wave15
  - metadata
  - native
  - parity
dependencies:
  - TASK-137
priority: high
ordinal: 145000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-exports plus the pinned research fork. Feed original indexed GPU bodies, EOF, opaque closure types, substitutions and allocations into rustc metadata. Verify stock consumers see original definitions, never callback declarations or host body builders. Advance the remaining TASK-120 work. Respect the runtime phase contract, including any required post-lowering passes, while keeping optimization decisions on device.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare metadata-only and combined rlib imports, original and edited, resolved and typed, with independent stock execution and original owner and generic call graphs. Reject changed cleanup, swapped parent or stale dependency. Keep host provider guards.
- [ ] #2 Time GPU, final transfer, host interning, metadata, metadata imports and the whole job separately. Block release on unproven MIR phase, linkage or cleanup obligations. Record exact missing device decisions.
- [ ] #3 Check standalone rmeta type import separately from stock execution against the isolated combined rlib. Reject an omitted required body. Derive or prove empty required constants, mentioned items and promotions. Validate Initial through PostCleanup to Optimized against the pinned compiler. Full specialization parity stays in TASK-120.
<!-- AC:END -->
