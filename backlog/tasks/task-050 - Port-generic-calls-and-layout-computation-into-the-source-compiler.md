---
id: TASK-050
title: Port generic calls and layout computation into the source compiler
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T15:12:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - types
dependencies:
  - TASK-049
priority: high
ordinal: 51000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-types to replace GPU6’s CPU-generated candidate dictionary for source compilation. Resolve local types and trait-free generic functions under explicit Copy bounds, compute aggregate and enum layouts, infer substitutions and discover reachable specialized bodies on device. Keep the whole source pipeline resident.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile unchanged choose.rs from whole-instances and a new fixture with nested calls, unreachable templates, closures and two distinct concrete layouts. Compare every reachable instance, layout and observable return with independent rustc diagnostics and linked clients. Distinguish required host-provided target ABI constants from device-derived decisions.
- [ ] #2 An absent generic edge, incompatible substitution and bad enum tag must fail the acceptance check. Verify no precomputed instance list, field offsets or body types enter the request. Record trace and matched timings in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation QA + architecture review at 616db92ce. Pinned rustc_metadata/src/rmeta/encoder.rs:1977 writes trivial_const(def,(mir::ConstValue,Ty)) instead of CTFE MIR. Stock rustc_const_eval/src/const_eval/eval_queries.rs:377,468 consumes this directly, including Indirect via const_val_to_op. Encode GPU-selected repr(u8/i8) tag bits as width-correct ScalarInt (including Signed::Neg=-1). Feed values directly using a source-interface trivial_const provider override or a dedicated encoder path. Default rustc_mir_transform/src/trivial_const.rs:52 calls typeck and omits tuples. Emit actual ADT declarations for fields, repr and explicit discr IDs. encoder.rs:1784 encodes them, :1176 also requires constructor CTFE MIR, mechanically constructed by rustc_mir_transform/src/lib.rs:542 shim::build_adt_ctor from declarations without source body passes. Separate ctor/constant serialization from 049’s zero local bodies gate. choose.rs requires matches! expansion. Test unchanged choose_client.rs (131,072 cases) against check_instances.fixture_values, plus independent size/alignment, tag and payload checks. Expect five public roots and pair/choose specialized at u8/u16/u64 (11 bodies). Trigger a wrong layout via a checked report before executing any invalid enum.

TASK-049 handoff. Preserve SRC2. Use candidates/source-rlib/check_library.py and nested compiler/rustc_driver_impl/src/gpu/whole/library.rs for pinned 520023de9 ABI and fork consumers. Keep real source spans registered even when host never parses bodies. For a richer device interface use an additional typed data channel inside the same final publication if needed. Explicitly guard all body queries even for metadata alone. HIR base reserves fixed function slots and lex.hpp NameWords=36. Rebuild worker/client digest on both code paths. SRC2 private linkage is intentionally absent from metadata. Account for all generated item symbols including ctors. Ensure changed metadata format stays stock-readable.
<!-- SECTION:NOTES:END -->
