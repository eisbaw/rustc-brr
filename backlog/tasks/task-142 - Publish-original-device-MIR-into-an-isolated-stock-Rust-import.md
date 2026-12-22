---
id: TASK-142
title: Publish original device MIR into an isolated stock Rust import
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T09:08:00Z'
labels:
  - research
  - wave15
  - metadata
  - native
  - parity
dependencies:
  - TASK-137
priority: high
ordinal: 145000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-exports plus the pinned research fork. Feed original indexed GPU bodies, EOF, opaque closure types, substitutions and allocations into rustc metadata. Verify stock consumers see original definitions, never callback declarations or host body builders. Advance the remaining TASK-120 work. Respect the runtime phase contract, including any required post-lowering passes, while keeping optimization decisions on device.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare metadata-only and combined rlib imports, original and edited, resolved and typed, with independent stock execution and original owner and generic call graphs. Reject changed cleanup, swapped parent or stale dependency. Keep host provider guards.
- [x] #2 Time GPU, final transfer, host interning, metadata, metadata imports and the whole job separately. Block release on unproven MIR phase, linkage or cleanup obligations. Record exact missing device decisions.
- [x] #3 Check standalone rmeta type import separately from stock execution against the isolated combined rlib. Reject an omitted required body. Derive or prove empty required constants, mentioned items and promotions. Validate Initial through PostCleanup to Optimized against the pinned compiler. Full specialization parity stays in TASK-120.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
After the requested cold service screen, use private opt-in LRM1 publication with all existing body-provider traps. Require phase proof and exact attribution of any host pass. Stock diagnostic references remain independent.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-29d97064 supports H-54b20f2c for the pinned lexer only. GX10 just lexer-exports on 626e5fd37 passed both entry policies and source edits, independently imported scalar-only standalone metadata, 35 runtime bodies plus EOF from the combined archive, 53 immutable allocations and 54 uses. Both clients and the edited Unicode probe execute. GPU lowers discriminants and splits one critical edge. Host interns and validates, rebinds one lifetime, gathers zero required constants, zero promotions and 148 mentioned items, encodes metadata and links. Eight failure controls per boundary. Both policies passed CUDA memcheck, synccheck and racecheck. Warm typed/resolved workers 4.100/7.102 ms vs CPU 1.693/1.886 ms. Cold diagnostic library 487/443 ms vs stock 163/165 ms and CPU 111/76 ms. Fixed-order with file IO and prepared dependency. No claim for Cargo. All 34 original lexer keys and 26 extra across both clients. Refer to TASK-120 for path and direct edge audit.
<!-- SECTION:FINAL_SUMMARY:END -->
