---
id: TASK-120
title: Export the original generic lexer bodies and instance graph
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T08:40:00Z'
labels:
  - research
  - wave11
  - native
  - metadata
dependencies:
  - TASK-116
  - TASK-119
  - TASK-130
  - TASK-137
  - TASK-142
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-be62f22b. Compare explicit -Zverbose-internals mono rows, allocations, original MIR exports and substitutions. Pursue the device payload independently of the unfinished TASK-119 location mapping. Keep experimental output isolated until parity permits integration.

H-be62f22b falsified by E-0a5c1a13. GX10 just lexer-instances exports 35 native templates and one scalar, three closure environments, 54 uses of 53 immutable strings, rejects five mutations, matches both native policies across 2193 threaded instructions and traces 16 concrete callbacks from both consumers. The CPU forwarders still publish only four changed bodies, missing 31 original bodies, and upstream client mono items disappear. Keep both ACs open. Remaining integration depends on TASK-119 location and place mapping. Restore original optimized MIR, allocation locations and generic publication before using this result for full coverage.

E-0a5c1a13 control has no standalone optimized bodies, 35 in combined rlib. Require decoded original bodies, parents and specialization graph on separate isolated stock roundtrips. Exchange a compatible wrong parent or upstream metadata with identical .text.

After E-d45d2ab8 and E-bdf4cc47, use TASK-130 for the actual device MIR before integration. Distinguish the 35 optimized exports from EOF. Original generic execution and metadata verification remain prerequisites for original coverage.

TASK-130 produced a checked private LRM1 payload E-562dd346 from both policies. It is not yet a rustc_middle::mir::Body. Require a mechanical decoder, native metadata integration and original execution through isolated stock import. Retain the original gates including full mono, specialization, CTFE and wrong-parent rejection.

E-05c5b9a0 now verifies private interning, not publication. Need complete phase transition and registered metadata providers, required const and mentioned-item inventories, ABI-compatible imports and execution. Device decisions must stay on the GPU. No stock validation of generated behavior until the fresh generic consumers run.
<!-- SECTION:NOTES:END -->
