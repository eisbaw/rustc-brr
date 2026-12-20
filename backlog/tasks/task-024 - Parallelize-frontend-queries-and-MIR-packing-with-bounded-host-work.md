---
id: TASK-024
title: Parallelize frontend queries and MIR packing with bounded host work
status: To Do
assignee: []
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T21:55:00Z'
labels:
  - wave2
  - frontend
  - mir
dependencies:
  - TASK-023
priority: high
ordinal: 24000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/parallel-prep. Implement an opt-in compiler change to reduce measured frontend or preparation time, including deterministic parallel or pipelined MIR packing and a bounded frontend job policy. Compare against identical serial processing and stock rustc.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Demonstrate the change inside rustc on GX10. Measure work and span, packed bytes, stage breakdown, compiler and Cargo wall on real and large inputs. Guard tiny inputs against launch overhead.
- [ ] #2 Verify serial equivalence, deterministic diagnostics, ABI, clean and edited Cargo results, multiple job counts and bounded memory. Record a matched prediction and measurements in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use rustc's own bounded parallel iterators such as par_map, deterministic relocation of per-body offsets and first error in stable source order. Own fork bundle and gitlink together.
<!-- SECTION:NOTES:END -->
