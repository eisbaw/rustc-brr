---
id: TASK-067
title: Run original Rust body analysis through checked MIR and ELF on native CUDA
status: To Do
assignee: []
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-21T22:47:00Z'
labels:
  - wave5
  - research
  - native
  - analysis
dependencies:
  - TASK-066
  - TASK-065
priority: high
ordinal: 70000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/resident-analysis for the primary port. Take the whole resolved input and transfer query ownership together. Adapt rustc_hir_typeck, obligation solving, THIR, MIR, rustc_borrowck and drops into indexed native device work. Keep closure families within inference roots. Connect to native code generation on device. No Wasm or intermediate host queries. Measure mechanical host rmeta encoding from completed device facts including exported MIR for codegen and CTFE, opaque types and allocation closure. A tripwire must reject host reanalysis after handoff. Distinguish this from native on-device metadata encoding. Compare inferred substitutions at output and enumerate forced earlier queries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile one frozen rustc_lexer input and import it from an independent stock caller. Match types, loans, CFGs, monomorphizations, native execution and one invalid borrow diagnostic against the pinned compiler.
- [ ] #2 Trace one source-to-object journey with CPU stages named. Show per-root and within-body GPU work, one device-resident compilation region and no hidden callbacks. Time the entire region against pristine and an equivalent indexed CPU schedule with matched flags and report misses.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use the TASK-065 dense layout as the first native analysis control and compare reusable device pointers. E-a5b8e09c is a dependency replay only. E-50adcb4d shows the importance of moving typeck and well-formedness before MIR_checking. The two measured graphs already forced 1033 and 2499 typeck roots by that point.

TASK-066 E-b350ea6b. Extend QIN1 projection for missing payloads and operand edges before using as semantic input. Include constant owner links, implicit vs explicit lifetimes and independent crate identity. No reconstruction from stock answers. Retain the earliest unsupported case, report which local providers remain unported and refuse partial artifacts.
<!-- SECTION:NOTES:END -->
