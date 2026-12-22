---
id: TASK-162
title: Keep dependency, lexer and consumer code resident through the final CUDA link
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:37:00Z'
labels:
  - research
  - wave18
  - native
  - graph
  - linker
dependencies:
  - TASK-161
priority: high
ordinal: 165000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-resident. Move all four compilation requests into one CUDA context. Preserve per-build device storage and let the existing consumer linker select freshly generated dependency and lexer objects there. Remove archive re-upload of resident code. Keep stock-importable Cargo artifacts and disclose remaining CPU queries, metadata, packaging and any required copies. Compare the current PIE packet as a control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Trace one real four-unit build from original input through final AArch64 execution. Match the CPU worker and verify library selections and loader providers, cleanup and dependency edit behavior. Count every intermediate copy and distinguish storage resident across requests from a fully GPU compiler.
- [x] #2 Bind device handles to the build, inputs and selected Cargo imports. Reject cross-build, expired or changed handles before publication. Verify release after failure, independent target reuse and a clean retry. Measure the real time and bytes saved or identify the exact unresolved admission.
- [x] #3 Verify exact Unicode and lexer archive members and the consumer constant value. Release after completion or cancellation, protecting delayed consumers. Worker restart with a consumer-only edit must use explicit verified and timed rehydration from current-target Cargo artifacts or fail closed. No archive rehydration on clean trials.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 development E-d9a32df4. Both CPU and GPU matched PIE1 and PIE2 on typed and resolved input, including matched executable bytes, actual imports and 52-kernel traces. Initial PIE1 expected native code even from metadata-only bench_input. Added strict validation of its two metadata members. Review identified the identical-sibling case. Decoupled producer and transport IDs, tested both misroutes and a valid consume. Aligned selectors in Cargo and fork after the first restart experiment spuriously invalidated the lexer. Retest passed no-op before the leaf edit and refused that edit with three fresh dependencies. Release run follows.

GX10 Nix just graph-resident E-128fb5ad D-17ac6291. Both link protocols and entry policies produce identical final AArch64 bytes. One CUDA context, 52 kernels, 23.009 ms kernel union, no overlap. SRC4 resolve_modules and lower_bundle cost 4.964 and 5.482 ms. Scoped graph storage skips 201552 H2D bytes on the final request. Added 78544 D2D. Full LPB1 also travels to host for publication, and mapped readbacks of 16480 + 64 + 144560 bytes remain. CPU owns Cargo, rustc projection, metadata, packaging and consumer MIR. Persistent fresh-target medians stock 404.545, matched CPU 376.540, CUDA 374.843 ms after warmup. Paired 1.036 and 1.008, below 2x and 10x. CUDA saved a median 15.443 ms vs its PIE1 control in this short run. Individual deltas vary in sign. Host no-op and post-restart refusal proved. Experimental only.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Four native stages and the final link reuse per-build GPU objects with a bounded lifetime. H-e308cf83 supported for placement only. Consumer-only restart edit fails closed. No suite speedup claim.
<!-- SECTION:FINAL_SUMMARY:END -->
