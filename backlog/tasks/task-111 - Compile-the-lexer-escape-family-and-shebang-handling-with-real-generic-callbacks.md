---
id: TASK-111
title: >-
  Compile the lexer escape family and shebang handling with real generic
  callbacks
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T04:18:00Z'
labels:
  - research
  - wave10
  - native
  - closures
  - generics
dependencies:
  - TASK-108
priority: high
ordinal: 114000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build candidates/lexer-callbacks from the actual typed crate. Use the existing escape control but integrate all 23 outstanding handwritten and closure bodies with live callback state and explicit external obligations. Preserve the true source range and encoding rules.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Check all 17 remaining handwritten roots including nested closures against the typed inventory and stock MIR. Exercise each public API, raw and byte cases and shebang handling, original and changed callbacks, an invalid borrow and an omitted dependency per TESTING.md.
- [x] #2 On GX10 execute native output against pristine Rust with two independent callback types. Measure a single device-resident region and equivalent CPU algorithm. Separate private callback trampolines, externally provided functions and generic export requirements.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Compile the remaining 17 roots including 6 nested closures through the typed selector. Use an erased callback ABI with two independent stock Rust FnMut clients. Observe changed ranges, ordered errors, and mutation across invocations. Check a missing callee and E0499 before timing the GX10 release pair.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Prove device callback execution here. Downstream specialization from exported MIR belongs to TASK-115.

H-2eccbc16 supported by E-77609354. GX10 just lexer-callbacks produced 23 live native functions from 17 roots including 6 nested closures. Both callbacks matched all 488 events and the byte-only edit, plus scalars, flags, shebangs and both refusal probes. Nsight saw ten kernels and two transfers. Warm CUDA 685 us vs CPU 507 us. Native Rust generic MIR and unwind still separate. QA and architecture GO after ADR and event boundary hardening. Local just e2e passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Compile all remaining handwritten lexer roots and closures on device with synchronous private callback ABI. Whole-module integration and unwind are TASK-112. Generic specialization is TASK-115.
<!-- SECTION:FINAL_SUMMARY:END -->
