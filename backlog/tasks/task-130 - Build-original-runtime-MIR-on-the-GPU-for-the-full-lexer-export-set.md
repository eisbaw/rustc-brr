---
id: TASK-130
title: Build original runtime MIR on the GPU for the full lexer export set
status: To Do
assignee: []
created_date: '2026-12-22T07:31:00Z'
updated_date: '2026-12-22T07:32:00Z'
labels:
  - research
  - wave13
  - native
  - metadata
dependencies:
  - TASK-119
  - TASK-125
priority: high
ordinal: 133000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-runtime-mir for the device side of TASK-120. Lower whole-body LIR and place information into typed runtime MIR. Port the relevant pinned MIR construction, substitution and cleanup decisions with indexed storage. Preserve generic FnMut and original closures before erasure. No answer tapes, host MIR construction or stock replay. The existing LIX1 inventory is a starting point only. Publish nothing from a partially lowered module.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Produce executable MIR operations and control flow with locals, projections, typed arguments, aggregate and closure fields, guard and unwind paths, immutable data and EOF from device facts for every one of the 35 original optimized exports. Validate at both resolved and typed boundaries. Check original item ownership and parent substitutions. Preserve failure paths on changed input.
- [ ] #2 Decode and intern mechanically in the private fork with query tripwires or validate a private runtime MIR reader before integration. Compare stock semantics after compilation, explaining any normalized difference. Reject missing or reordered operands, equal-count parent swaps and lost cleanup. Report time and footprint against matched CPU on GX10. TASK-120 owns actual isolated metadata import and generic execution.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
EOF is a separate scalar, never part of the 35 optimized bodies. Account separately for the 53 immutable strings, their 54 uses and any relocations or promotions. Require original argument and closure identity and cleanup. Cross-check at least one source change against fresh pristine outputs.
<!-- SECTION:NOTES:END -->
