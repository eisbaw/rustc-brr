---
id: TASK-041
title: Compile the entire rustc_lexer dependency to a GPU-generated AArch64 object
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T07:25:00Z'
labels:
  - wave3
  - whole-crate
  - abi
  - lexer
dependencies:
  - TASK-040
priority: high
ordinal: 41000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The frozen compiler inventory has 74 rustc_lexer MIR bodies. Use candidates/whole-lexer for enums, variant layouts, string and iterator code, multi-target branches and external library calls, plus any required cleanup, panic and debug formatting paths. Preserve the frozen release settings and native library contract. Handle every collected definition across CGUs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile the unchanged registry dependency and account for all mono items, symbols, constant data and unresolved runtime imports. Reject missing relocations or fallback. Demonstrate with matched rustc and an independently linked CPU client.
- [ ] #2 Compare token streams, lengths, escapes, Unicode and malformed inputs with stock, including panic behavior and linked call sites. Prove a wrong result is caught and record GX10 costs and residual CPU stages in Hyp.
- [ ] #3 Demonstrate the TASK-039 unwind contract for all emitted definitions, imported calls and any panic paths under the frozen release settings. If any call can unwind, preserve unwinding through the generated frames and test behavior with a caller that catches it.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
See TASK-040 for inline policy and actual caller ownership. Architecture suggestions to verify. Include GPU-emitted .eh_frame now, CIE zR + per-function FDE with PREL32 reloc, saved FP/LR, callee-saved register rules, CFA matched exactly to prologue and EVERY return (remember/restore state or single epilogue). Ordinary UnwindAction::Continue can pass through via CFI without personality. Reject Cleanup/Terminate unless implementing LSDA; check monomorphized reachable blocks and tcx.find_noop_landing_pads_for_instance as rustc_codegen_ssa/src/mir/mod.rs:221–244. Verify with catch_unwind + Drop witness on a bounds check and readelf -wf. Lexer Token is large, add indirect result (AArch64 x8) and aggregate PassMode::{Cast,Indirect} from tcx.fn_abi_of_instance. Use TyAndLayout::for_variant + fields.offset; direct/niche discriminants see codegen_ssa/src/mir/place.rs:497–548. Handle foreign fmt imports, Abs64 relocation vectors, and vtable-backed Debug shims. Explicitly classify downstream generic unescape<F> instantiated by consumers as CPU-owned.
<!-- SECTION:NOTES:END -->
