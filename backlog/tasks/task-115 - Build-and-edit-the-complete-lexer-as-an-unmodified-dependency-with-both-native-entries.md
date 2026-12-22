---
id: TASK-115
title: >-
  Build and edit the complete lexer as an unmodified dependency with both native
  entries
status: To Do
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T04:00:00Z'
labels:
  - research
  - wave10
  - journey
  - cargo
dependencies:
  - TASK-112
  - TASK-113
  - TASK-114
priority: high
ordinal: 118000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-library to connect TASK-112 and TASK-113 through the mechanical metadata publisher to an unchanged stock consumer, the complete frozen compiler package and a fresh generic caller. Revisit original TASK-067, TASK-068, TASK-069 directly.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exercise all original acceptance checks for the two full library paths. Include generic specialization from emitted MIR, stock runtime and panic behavior, separate metadata requests, API break and repair, no-op, semantic edit, provider refusal, wrong object and live recovery. Do not close upstream tasks for partial delivery.
- [ ] #2 Compare clean and edit costs on GX10 against pristine, disabled and matched CPU for each policy, including all startup, production guard and host costs. Attribute readiness and actual eligible overlap. Report both thresholds, preserve negative results and update the TASK-073 eligibility decision.
- [ ] #3 Implement the complete Rust ABI and closure of missing rows from TASK-114 for both boundaries, including opaque types, exported codegen and CTFE MIR and reachable allocations. Keep guards through publication.
- [ ] #4 Freeze the combined rlib before generating a new generic consumer. Trace downstream CPU specialization from imported MIR and native archive member selection. Removing required exported MIR must break the consumer. Reject a borrowed iterator escape.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use E-54505087 full/link and full/metadata inventory and raw row dumps separately. 384 original versus 119 projected definitions, 35 optimized MIR, one trivial const, 53 reachable allocations in combined, no full generic symbol exports, nine concrete. Retain the IPB1 stale-packet control including same-scope replay. Resolve remaining projection, dependency ABI and unwind differences explicitly.
<!-- SECTION:NOTES:END -->
