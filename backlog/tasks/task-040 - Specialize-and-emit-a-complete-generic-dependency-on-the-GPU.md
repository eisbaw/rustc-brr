---
id: TASK-040
title: Specialize and emit a complete generic dependency on the GPU
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T07:25:00Z'
labels:
  - wave3
  - whole-crate
  - mono
  - generics
dependencies:
  - TASK-039
priority: high
ordinal: 40000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/whole-instances to move reachable-instance discovery and specialization onto the GPU for the full unicode-xid dependency of the frozen compiler package. Include closure environments, generic substitutions, symbols, statics, direct calls and shims as needed. Carry required semantic facts and templates as indices. Isolate remaining host collection and metadata costs. A host-supplied list of already specialized bodies cannot demonstrate device instantiation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Match the generated inventory against an independent pinned rustc mono dump for the same roots, including at least one real generic instantiation and a multi-instantiation fixture. Require failure on a missing instance and forbid LLVM body fallback.
- [ ] #2 Verify every scalar against the original predicates and verify native symbols reach the client. Record root and reachable counts, remaining CPU queries, code size, quality and full compilation times on GX10 in Hyp.
- [ ] #3 Inventory stock and matched materialized roots plus pre-inline generic sites under the pinned release policy first. Both unicode-xid 0.2.6 methods carry explicit inline attributes. Account for caller-owned copies and prove execution of both GPU predicates. If binary_search_by leaves no real generic instance, use an additional pinned generic dependency or matched materialization diagnostic for specialization. Keep the two frozen libraries mandatory. An inlined CPU-only consumer or data-only archive must fail coverage.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation review of 52ff6e01b and the pinned inputs. Confirm these design leads against latest fork and native inventory. Common selector parser in a lower-level crate (e.g. rustc_session), called from driver lib.rs:235, gpu.rs:90 and rustc_codegen_ssa/src/codegen_attrs.rs:663. In matched LLVM and GPU builds materialize local non-generic Fn + AssocFn with InlineAttr::Hint as Never (or None under threshold Never), preserving forced inline and generics. -Zcross-crate-inline-threshold=never alone loses to explicit hints at rustc_mir_transform/src/cross_crate_inline.rs:53. rustc_metadata/src/rmeta/encoder.rs:1197 then omits optimized MIR, mono roots at rustc_monomorphize/src/collector.rs:1753 include reachable exports, should_codegen_locally:1108 links consumers. Reject always_encode_mir. unicode-xid tables.rs:40,847 statics are *references to anonymous slice allocations*, needing multiple relocation-capable frozen data nodes. Use separate non-ASCII client 'αβ á' since rustc_lexer/lib.rs:146,157 short-circuit ASCII. Prove calls via executed symbol breakpoint or untimed deliberate wrong predicate.
TASK-040 template path: use tcx.instance_mir(inst.def) for one raw Body per InstanceKind, symbol and ABI records keyed by Instance (not DefId), coalescing Internal duplicates across CGUs by identical Instance. rustc_codegen_ssa/src/mir/mod.rs:213–231 shows instantiate_mir_and_normalize_erasing_regions(...EarlyBinder::bind(tcx, mir.clone())) for a host ORACLE only. Keep template operations shared; supply per-type ABI, field offsets, call resolver and const facts. Device starts solely at reachable non-generic roots, follows indexed template call edges, chooses substitutions and trait/closure target, specializes widths/strides/places in reserved slots and rejects absent facts. Compare device inventory with independent -Zprint-mono-items=yes, include unreachable template control. Resolve direct fn via ty::Instance::expect_resolve, address via resolve_for_fn_ptr (collector.rs:965), tcx.should_codegen_locally controls imports. Binary_search_by core/slice/mod.rs:3000 uses FnMut, Result, Ordering (signed -1/0/1) and select_unpredictable. Matched low MIR inline hint threshold may preserve generic; check actual dump.
Important lexer path: rustc_lexer-0.1.0/src/lib.rs:94–103 returns impl Iterator from std::iter::from_fn, whose closure typically instantiates in the CPU consumer. Prevent same-crate MIR inlining of first_token into that closure too. Apply InlineAttr::Never to eligible non-generic local Fn/AssocFn roots without forcing Always or Force attributes. Keep downstream closure metadata as required by Rust and report consumer instantiations explicitly. Confirm executable control reaches GPU first_token, then Unicode via untimed input; stock and fork --emit=mir/-Zprint-mono-items=yes diagnostics should distinguish caller ownership. For cgus, MonoItemPartitions.all_mono_items is only DefIdSet; use per-CGU items keyed by Instance for verification.
<!-- SECTION:NOTES:END -->
