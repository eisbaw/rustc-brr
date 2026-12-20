---
id: TASK-005
title: Prepare differential execution and miscompile reduction on GX10
status: To Do
assignee: []
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:53:00Z'
labels:
  - correctness
  - gx10
dependencies:
  - TASK-004
references:
  - PRD.md
priority: high
ordinal: 5000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Create an independent oracle for the selected Rust subset. Compare the CPU control with each candidate and preserve minimized failures.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exercise branches, calls, loops, generics, integer boundaries, aggregates, memory, drops and ABI crossings. Test rejected features explicitly.
- [ ] #2 Compare observable behavior, exit status, symbols, relocations and linked execution. Verify the harness detects a perturbed result.
- [ ] #3 Keep inputs, seeds, compiler revisions and reproduction commands for failures. Block timing claims on any unexpected mismatch.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-004. Follow candidates/resident-mir/README.md first native program. Compare kernel.o linked independently into identical Rust FFI drivers, preserve CALL26 targets on GPU. Aggregates, pointers, memory, drops and unwind are explicit rejection cases until supported. Use -Zvalidate-mir=no, panic abort and overflow checks off. A mismatched output and an unsupported case that silently succeeds must both fail the harness.
<!-- SECTION:NOTES:END -->
