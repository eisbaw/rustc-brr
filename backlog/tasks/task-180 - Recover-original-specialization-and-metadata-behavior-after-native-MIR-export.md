---
id: TASK-180
title: Recover original specialization and metadata behavior after native MIR export
status: Done
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T15:33:00Z'
labels:
  - research
  - wave20
  - native
  - abi
  - mir
dependencies:
  - TASK-175
priority: high
ordinal: 183000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-specialization. Resume TASK-149 from E-75e5c435. Compare transformations used by the pinned optimized MIR providers and carry them to the GPU before export. Explain 43 excess keys, 14 parameter attribute discrepancies, changed call multiplicity and allocation or CTFE differences. Do not strengthen any attribute without an equivalent proof.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Use pristine and novel downstream callers from frozen archives. Compare actual substitutions, reachable keys, direct and indirect uses, cleanups, metadata payloads, instances and symbols on both original and edited libraries. Preserve host synthesis traps and reject incorrect rows. Recheck TASK-067, TASK-115 and TASK-149 against remaining gaps.
- [x] #2 Compare host and device compile cost, generated text, stack, startup and scaled runtime vs matched control on GX10. Require balanced PRD pairs for any program quality claim. Keep unresolved gaps explicit.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use a guarded LRM1 device pass for core methods with known semantics. Compare CPU and CUDA exports against unchanged direct-mode records and stock original and edited downstream clients. Inspect payload discrepancies, generated text, calls, stack, startup and repeated runtime. Keep host synthesis disabled and reject malformed specializations.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
61424217e and private 7cd57601a. Nix just lexer-specialization on GX10. E-d26204f8 retains the initial canceled checksum failure. H-5c7d5908 supported narrowly by E-05c21fc9. 41 of 130 calls specialized in GPU block emission without extra launch. Independent direct-record replay and wrong-opcode probes passed both inputs on both source revisions. Matched CPU and CUDA exports and stock imported results agree. Host still expands the specialized schema and publishes metadata. 43 to 31 surplus instances across two clients, all observed. Added/missing direct calls now 104/19 and 49/10. 14 of 66 payloads still differ. The discrepancy on 42,61,83,233,271 includes parameter moves after optimization. Do not rely on the current zero fields there as proof of readonly or no escape. Remaining original loan, exact CFG, CTFE, ABI and instance work in TASK-067, TASK-115 and TASK-149 remains open. Static indirect branches have unresolved destinations. E-05c21fc9 contains original and edited stock optimized MIR and retained direct and specialized metadata and symbol comparisons. Fixed-order compilation diagnostics only. Ten balanced program pairs per input. The repeated client took 4.087 to 4.235 times stock and 1.006 to 1.009 times direct. Keep this arm out of production and Cargo scoring.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Measured GPU core-call specialization on the frozen lexer. Removed 12 surplus downstream instances across both clients. No improvement in generated program quality or attribute equality.
<!-- SECTION:FINAL_SUMMARY:END -->
