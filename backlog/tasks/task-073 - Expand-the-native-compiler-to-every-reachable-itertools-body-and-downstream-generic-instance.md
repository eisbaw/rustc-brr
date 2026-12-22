---
id: TASK-073
title: >-
  Expand the native compiler to every reachable itertools body and downstream
  generic instance
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-22T16:42:00Z'
labels:
  - wave5
  - research
  - rustc
  - generics
  - deferred
dependencies:
  - TASK-069
  - TASK-070
  - TASK-078
priority: high
ordinal: 76000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/resident-generics. Move original inference and query dependencies for the whole library and consuming program into resident native queues. Retain all registered controls. Separate this coverage milestone from any speed recommendation. Measure mechanical host rmeta encoding from completed device facts including exported MIR for codegen and CTFE, opaque types and allocation closure. A tripwire must reject host reanalysis after handoff. Distinguish this from native on-device metadata encoding. If typed HIR won the journey, retain it as the host-inferred control. Only claim device inference after the resolved path supplies substitutions without host inference.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use unchanged itertools and generic. Match pinned stock instantiations and closures, type and MIR facts, cleanup and native outputs. Reject a skipped root and a stale dependency.
- [ ] #2 Measure the full unit against pristine and same-algorithm CPU including all hidden setup. Report CPU stages, device memory and ready work, plus native runtime and size. Test independent roots and serialized execution on GX10.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Deferred by the explicit TASK-069 and TASK-078 correctness branch. E-0dbf5144 neither native pre-MIR policy delivered even the smaller lexer. Require the revised approach to pass TASK-069 before attempting whole itertools.

E-99809429 is a successful Cargo delivery of original lexer metadata. TASK-067 still has extra instances and TASK-115 needs complete row/ABI closure. TASK-069 remains pending upstream parity. Keep the original admission conditions.

E-26d59ad0 pinned release profiles on GX10 show 581.639 ms type or trait query union and 246.642 ms borrow in itertools (1190 ms), 642.990 and 348.495 ms in serde_core (1560 ms). LLVM 13.242 / 15.736 ms. Nested query costs overlap. E-66c888d8 proves the existing lexer CUDA replacement only. Generic stock parity remains open.
<!-- SECTION:NOTES:END -->
