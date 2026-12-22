---
id: TASK-120
title: Export the original generic lexer bodies and instance graph
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T09:09:00Z'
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
- [x] #1 Trace stock local and downstream instance keys including parent and type substitutions for both unchanged consumers. Verify original reachable codegen and CTFE bodies, allocation closure and opaque captures separately. Preserve guard failures through publication. Match contents, promotion and relocation targets. Reject swapped parent substitutions even at equal counts.
- [x] #2 Use isolated stock imports, unseen closures and panic recovery with both boundaries. Reject missing MIR, allocation or stale source and time end-to-end including metadata. No hand-coded host MIR or stock-answer input.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-be62f22b. Compare explicit -Zverbose-internals mono rows, allocations, original MIR exports and substitutions. Pursue the device payload independently of the unfinished TASK-119 location mapping. Keep experimental output isolated until parity permits integration.

H-be62f22b falsified by E-0a5c1a13. GX10 just lexer-instances exports 35 native templates and one scalar, three closure environments, 54 uses of 53 immutable strings, rejects five mutations, matches both native policies across 2193 threaded instructions and traces 16 concrete callbacks from both consumers. The CPU forwarders still publish only four changed bodies, missing 31 original bodies, and upstream client mono items disappear. Keep both ACs open. Remaining integration depends on TASK-119 location and place mapping. Restore original optimized MIR, allocation locations and generic publication before using this result for full coverage.

E-0a5c1a13 control has no standalone optimized bodies, 35 in combined rlib. Require decoded original bodies, parents and specialization graph on separate isolated stock roundtrips. Exchange a compatible wrong parent or upstream metadata with identical .text.

After E-d45d2ab8 and E-bdf4cc47, use TASK-130 for the actual device MIR before integration. Distinguish the 35 optimized exports from EOF. Original generic execution and metadata verification remain prerequisites for original coverage.

TASK-130 produced a checked private LRM1 payload E-562dd346 from both policies. It is not yet a rustc_middle::mir::Body. Require a mechanical decoder, native metadata integration and original execution through isolated stock import. Retain the original gates including full mono, specialization, CTFE and wrong-parent rejection.

E-05c5b9a0 now verifies private interning, not publication. Need complete phase transition and registered metadata providers, required const and mentioned-item inventories, ABI-compatible imports and execution. Device decisions must stay on the GPU. No stock validation of generated behavior until the fresh generic consumers run.

H-36b6d24c. Test imported specialization on the original device MIR independently of the earlier erased control. Compare actual parent-to-helper-to-callback paths even when inlining changes the direct edges. Record all excess keys and edge differences separately, in addition to CTFE, allocation and local owner checks.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-b2c2df0f plus E-29d97064 for H-36b6d24c. GX10 just lexer-original-instances runs/lexer-exports-0bsdlg7q from the full just lexer-exports release root verified all 28 stock local owners with distinct native definitions, inventoried 47 external mono items, compared all original exports and captures including EOF, zero promotions and relocations, 53 immutable allocations and 54 uses. Stock and edited clients retain 19 and 15 original lexer keys and 12 and 4 concrete callback chains per policy. Rejected 8 same-count graph swaps plus actual parent, literal, omission, cleanup and input faults during publication. Imported clients exercise normal and unwinding paths and lifetime escape. Cold and component timing in E-29d97064. Exact codegen equality failed, 26 extra lexer keys and 39 other extras. Diagnostic LLVM IR has 46 removed and 274 added direct calls by multiplicity across both clients. These include the extra wrapper in every concrete path. The earlier erased ABI remains a separate falsified control.
<!-- SECTION:FINAL_SUMMARY:END -->
