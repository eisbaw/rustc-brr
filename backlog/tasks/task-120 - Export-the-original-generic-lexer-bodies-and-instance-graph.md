---
id: TASK-120
title: Export the original generic lexer bodies and instance graph
status: To Do
assignee: []
created_date: '2026-12-22T05:22:00Z'
labels:
  - research
  - wave11
  - native
  - metadata
dependencies:
  - TASK-116
priority: high
ordinal: 123000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-instances. Port original generic lowering and closure substitutions into the full native module. Reconstruct rustc optimized MIR, constants and allocations from computed device facts. A host encoder may intern and serialize completed facts. Keep the existing erased ABI as a comparison. Stock inventories are independent. Require the TASK-119 normalized CFG and identity mapping before integration. Compare standalone rmeta and combined rlib separately.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Trace stock local and downstream instance keys including parent and type substitutions for both unchanged consumers. Verify original reachable codegen and CTFE bodies, allocation closure and opaque captures separately. Preserve guard failures through publication. Match contents, promotion and relocation targets. Reject swapped parent substitutions even at equal counts.
- [ ] #2 Use isolated stock imports, unseen closures and panic recovery with both boundaries. Reject missing MIR, allocation or stale source and time end-to-end including metadata. No hand-coded host MIR or stock-answer input.
<!-- AC:END -->
