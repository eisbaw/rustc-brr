---
id: TASK-041
title: Compile the entire rustc_lexer dependency to a GPU-generated AArch64 object
status: Done
assignee:
  - '@lexer_port'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T08:44:00Z'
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
- [x] #1 Compile the unchanged registry dependency and account for all mono items, symbols, constant data and unresolved runtime imports. Reject missing relocations or fallback. Demonstrate with matched rustc and an independently linked CPU client.
- [x] #2 Compare token streams, lengths, escapes, Unicode and malformed inputs with stock, including panic behavior and linked call sites. Prove a wrong result is caught and record GX10 costs and residual CPU stages in Hyp.
- [x] #3 Demonstrate the TASK-039 unwind contract for all emitted definitions, imported calls and any panic paths under the frozen release settings. If any call can unwind, preserve unwinding through the generated frames and test behavior with a caller that catches it.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Encode wide indexed MIR, ABI, immutable graph and layout facts for complete rustc_lexer. Compile them into one ELF on GPU with unwind records. Compare matched mono inventory, linked behavior and panic paths on GX10. Record traces, limits and negative controls in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
See TASK-040 for inline policy and actual caller ownership. Architecture suggestions to verify. Include GPU-emitted .eh_frame now, CIE zR + per-function FDE with PREL32 reloc, saved FP/LR, callee-saved register rules, CFA matched exactly to prologue and EVERY return (remember/restore state or single epilogue). Ordinary UnwindAction::Continue can pass through via CFI without personality. Reject Cleanup/Terminate unless implementing LSDA; check monomorphized reachable blocks and tcx.find_noop_landing_pads_for_instance as rustc_codegen_ssa/src/mir/mod.rs:221–244. Verify with catch_unwind + Drop witness on a bounds check and readelf -wf. Lexer Token is large, add indirect result (AArch64 x8) and aggregate PassMode::{Cast,Indirect} from tcx.fn_abi_of_instance. Use TyAndLayout::for_variant + fields.offset; direct/niche discriminants see codegen_ssa/src/mir/place.rs:497–548. Handle foreign fmt imports, Abs64 relocation vectors, and vtable-backed Debug shims. Explicitly classify downstream generic unescape<F> instantiated by consumers as CPU-owned.

Inspect diagnostic outputs detailed in TASK-040. Lexer first_token returns 32B via sret x8. TokenKind 24B, LiteralKind 16B, Cursor 24B, external scan_escape i64 and unescape_{byte,char} 16B sret. No available import for Chars::advance_by. It is #[inline] in library/core/src/str/iter.rs:50 and absent even from local nm symbols in pinned libcore/libstd. High inline thresholds inline Chars::advance_by into private Cursor::nth_char, retaining IntoIter<bool,32>. Source has only const n∈{0,1} at all nth_char sites (27 nth_char(0) and 9 nth_char(1) confirmed in threshold/rustc_lexer*.mir). Consider device interprocedural constant-range propagation over internal direct-call-only arguments, proving remainder < 32 and eliminating that whole chunk loop (first branch in core/src/str/iter.rs:54). Ensure branch proof checked against external/address-taken uses. No per-function fallback or name special-casing. Implement unwind if call through active drop glue is possible. Consider preserving compiler-generated derives as originally hinted via tcx.is_automatically_derived(tcx.parent(did.to_def_id())) for DefKind::AssocFn (rustc_middle/src/ty/mod.rs:2356) if otherwise needlessly overriding all InlineAttr::Never for materialization. Check matched policy deltas, preserve every actual collected root.

After TASK-040 fork 9020f9455, use RUSTC_GPU_WHOLE=rustc_lexer RUSTC_GPU_INSTANCES=1 RUSTC_GPU_BACKEND=llvm (or "$PWD/runs/whole") and --extern unicode_xid=runs/whole-instances-rlocw055/unicode_xid/gpu/libunicode_xid.rmeta plus standard release flags. GX10 runs/instances-dev/lexer/{mono,*.mir,*.ll} retained 86 mono items including Chars::advance_by. First GPU rejection core::str::<impl str>::find::<char> switchInt(move _6) -> [0: bb8, 1: bb9, otherwise: bb7]. Use candidates/whole-instances/probe.py require_trap for reached symbols and check_instances.py for exact -Zprint-mono-items plus -Cno-prepopulate-passes -Zinline-llvm=no pre-DCE symbols; check.unicode_source("rustc_lexer","0.1.0") for registry verification. Item tables or string pools with multiple pointers and nonzero addends currently deliberately rejected. Validate before preservation via generalized relocation lists.

Fork 83f9726b2 GPU7 and candidates/whole-lexer. GX10 just whole-lexer runs/whole-lexer-t2ypscoh, H-0de71d2b E-081e98d8 A-3f1e5e08. Full 86 matched definitions from 92 placements across six CGUs, 18 imports, 63 allocations, 28 data relocations, 86 FDEs. Independent linked CPU client matches pristine, disabled and matched LLVM over 18,100 inputs. 4 BRK probes, mutation changed 12,271 rows. Verified first_token empty input through caller Drop and catch, active cleanup refusal. Five malformed requests and five unsupported sources rejected. Nsight single 261276-byte upload, 491.968 µs kernels, 85152-byte ELF. Cold GPU 402.39 ms vs pristine 216.52 ms, single diagnostic sample. CPU still produces concrete MIR and metadata. No Cargo claim. Sanitizers, local e2e/test and GX10 regression gates passed. Hardening notes on TASK-046, selector implications on TASK-042.
<!-- SECTION:NOTES:END -->
