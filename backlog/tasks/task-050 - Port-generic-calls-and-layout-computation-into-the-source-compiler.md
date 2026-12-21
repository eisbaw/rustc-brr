---
id: TASK-050
title: Port generic calls and layout computation into the source compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T15:30:00Z'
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
- [x] #1 Compile unchanged choose.rs from whole-instances and a new fixture with nested calls, unreachable templates, closures and two distinct concrete layouts. Compare every reachable instance, layout and observable return with independent rustc diagnostics and linked clients. Distinguish required host-provided target ABI constants from device-derived decisions.
- [x] #2 An absent generic edge, incompatible substitution and bad enum tag must fail the acceptance check. Verify no precomputed instance list, field offsets or body types enter the request. Record trace and matched timings in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Build a GPU-owned typed item catalog and worklist for generic inference, aggregate layout and capture-aware closure calls. Emit typed MIR and ELF in a single submission. Compare full symbol and layout inventories with rustc and execute checked clients with fail-closed controls on GX10.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-implementation QA + architecture review at 616db92ce. Pinned rustc_metadata/src/rmeta/encoder.rs:1977 writes trivial_const(def,(mir::ConstValue,Ty)) instead of CTFE MIR. Stock rustc_const_eval/src/const_eval/eval_queries.rs:377,468 consumes this directly, including Indirect via const_val_to_op. Encode GPU-selected repr(u8/i8) tag bits as width-correct ScalarInt (including Signed::Neg=-1). Feed values directly using a source-interface trivial_const provider override or a dedicated encoder path. Default rustc_mir_transform/src/trivial_const.rs:52 calls typeck and omits tuples. Emit actual ADT declarations for fields, repr and explicit discr IDs. encoder.rs:1784 encodes them, :1176 also requires constructor CTFE MIR, mechanically constructed by rustc_mir_transform/src/lib.rs:542 shim::build_adt_ctor from declarations without source body passes. Separate ctor/constant serialization from 049’s zero local bodies gate. choose.rs requires matches! expansion. Test unchanged choose_client.rs (131,072 cases) against check_instances.fixture_values, plus independent size/alignment, tag and payload checks. Expect five public roots and pair/choose specialized at u8/u16/u64 (11 bodies). Trigger a wrong layout via a checked report before executing any invalid enum.

TASK-049 handoff. Preserve SRC2. Use candidates/source-rlib/check_library.py and nested compiler/rustc_driver_impl/src/gpu/whole/library.rs for pinned 520023de9 ABI and fork consumers. Keep real source spans registered even when host never parses bodies. For a richer device interface use an additional typed data channel inside the same final publication if needed. Explicitly guard all body queries even for metadata alone. HIR base reserves fixed function slots and lex.hpp NameWords=36. Rebuild worker/client digest on both code paths. SRC2 private linkage is intentionally absent from metadata. Account for all generated item symbols including ctors. Ensure changed metadata format stays stock-readable.

GX10 E-89d11907 linked to H-51baa0af, P-881da394 and criterion F-8e3ef006. The original source-rlib rejected records.rs at offset zero. First typed build caught a forbidden host tag typeck query. Dedicated declaration provider fixed it. Review caught scalar shadowing and std dependency injection. Verified after fixes via test controls and -Zls=root. Nested fork 6b8e98f5a and matching bundle restore from pristine shallow base. CLI-only notes 051/053/054/057 included. The SRC3 specialized language and private layout limits are documented in candidates/source-types/README.md. No claim for general well-formedness of templates or cold speed. 11+8 live definitions executed, both 131072-case output streams and metadata-only checks matched. Untimed mono oracle disables MIR inlining to expose two closure IDs. CUDA sanitizer replays clean, direct HtoD only 872/744 bytes. Stock-target ABI cold launch 360/346 ms vs stock 22/29 ms. Updated guard and hardening cases in TASK-057.

GX10 Nix just source-types, source-rlib, whole-source, whole-hir and whole-instances exited 0. Review coordinator confirmed QA and architecture GO after revisions, local just e2e and test exit 0 with 42 tests. Skipped unrelated modes and full frozen confirmation (TASK-056).
<!-- SECTION:NOTES:END -->
