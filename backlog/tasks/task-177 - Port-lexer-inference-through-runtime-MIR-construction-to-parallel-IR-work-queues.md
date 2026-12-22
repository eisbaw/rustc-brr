---
id: TASK-177
title: >-
  Port lexer inference through runtime MIR construction to parallel IR work
  queues
status: To Do
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:39:00Z'
labels:
  - research
  - wave20
  - native
  - cuda
  - mir
dependencies:
  - TASK-175
priority: high
ordinal: 180000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-dataflow. inferOwners and runtimeLocals still run single lanes per owner. Use indexed dependencies, parallel constraint resolution and program-point numbering across the full lexer graph. Keep closures, aggregates, matches, cleanup and repeated type substitutions resident. Compare against both serial and matched CPU schedules.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Preserve diagnostic sites and verify equivalent query results, inferred types, adjustments, places, calls and CFG including multiplicity. Check wrong imports, invalid loans and malformed late dependencies. Require original stock callers and edited behavior on valid inputs. Track actual multi-lane work per phase and the fraction still serialized.
- [ ] #2 Profile balanced short screens on GX10. Include launch, scratch, source preparation, final metadata and host gaps. Measure whole request and fresh Cargo across 1 and 8 targets. Distinguish changes in scheduling from changes in accepted IR or generated code.
- [ ] #3 Reject swapped, missing or duplicate edges even at constant totals. Demonstrate bounded progress on cycles, full queues, stalled siblings and cancellation before scratch reuse. No block may depend on scheduling another block to finish.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-176. E-9437158d measured 21.181 ms inferOwners and 8.089 ms runtimeLocals of 67.777 ms shared-stream active lexer time for eight real Cargo targets. Both stages still launch one lane per owner. Use per-slot worker with no gather wait as the matched CUDA scheduling baseline, keep all other work and pinned outputs constant. Verify actual concurrent IR processing and exclude trace allocator/synchronization effects from wall.
<!-- SECTION:NOTES:END -->
