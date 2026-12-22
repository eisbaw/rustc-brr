---
id: TASK-083
title: Return importable Rust declarations and native code together from resolved HIR
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T00:10:00Z'
updated_date: '2026-12-22T00:42:00Z'
labels:
  - research
  - wave6
  - native
  - metadata
  - abi
dependencies:
  - TASK-078
  - TASK-081
priority: high
ordinal: 86000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-rlib. Close the independent metadata gap demonstrated by E-0dbf5144. Package a supported non-generic library containing real classifier code and a conditional or arithmetic function. Return complete validated public declaration facts, symbol identities and ELF together. Permit a mechanical pinned host encoder like SRC2 with the CPU work accounted for. No stock or hidden body compilation. All output stays in disposable targets. Use either the established serial planner or an equivalent parallel schedule. This experiment does not require the planner speedup to succeed.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 On the pinned upstream ABI and stock sysroot have pristine rustc import metadata-only output and link its caller object to the matching combined archive. Require link failure with an old archive. Check execution against stock. State whether foreign-item semantics are retained. For both modes reject stale declarations and stale objects separately in fresh envelopes and a host MIR request before any dep-info, metadata, object or archive.
- [x] #2 Trace provider ownership through archive completion and report total wall and phase costs on GX10. Include matching CPU and disabled controls, native runtime and object size. List missing exported generic MIR, CTFE, layouts and allocations. Leave TASK-074 open for device metadata.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use H-4f035c8e and fresh QIN4 input linked to the exact source. Have the native compiler return public declaration facts and scoped ELF in one publication. Use a guarded declaration-only host encoder with stock sysroot. Test stale archives and changed declaration and object controls separately, then measure matched release.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
New measured prerequisite E-d1957e55. Existing QIN2/QIN3 lack visibility. Require explicit resolved declaration visibility from TASK-081. Link a public function normally, reject a stock import of pub(crate) with E0603, and never expose hidden declarations through the GPU ABI. Use a single root module for this experiment. Keep imports separate from unsupported reexports. E-2fbe348e demonstrates a valid metadata-only caller and stale archive rejection.

H-4f035c8e. E-c715d39a: in an isolated raw archive test with cuda-generated QIN2 bodies, a pristine metadata-checked caller linked to either stale or current archive returning 102 or 103. Use input-dependent public symbol identities. Keep the public signature constant for this negative test. Use the paired pristine ABI switch and real dependency instead of the hand-adapted pretest.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-1b5a1217. Pinned stock caller consuming GPU-built Rust metadata and native ELF matched pristine execution on all Unicode scalars and wrapping arithmetic. Metadata-only caller linked to combined archive and rejected stale body-only archive. E-2b96ce07 invalid bindings fixed and checked. Rejected changed argument under fresh scope, stale declarations, stale ELF and forbidden MIR before publication. Captured both guarded host processes and one H2D, seven kernels and final mapped result. Cold GPU library 558.6 ms vs CPU 46.2 and pristine 26.4. Public scalar Rust-ABI foreign items only. Metadata remains CPU, no exported generic MIR, CTFE, layouts or arbitrary allocations.
<!-- SECTION:FINAL_SUMMARY:END -->
