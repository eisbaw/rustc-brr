---
id: TASK-156
title: Fuse native compilation with final GPU linking under Cargo
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:52:00Z'
labels:
  - research
  - wave17
  - native
  - linker
  - cargo
dependencies:
  - TASK-155
priority: high
ordinal: 159000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/program-linked. Keep the final native consumer object resident through the GPU link, admit only the current Cargo-selected libraries. Preserve dep-info and real command behavior. Measure the unmodified four-unit compiler package under the frozen rules, labeling any new runtime separately.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Fresh cold and persistent paired three-group screen after warmup. Compare stock, same runtime host linker, matching CPU and device links. Check no-op, independently primed edits and fresh edited references, broken API and repair. Account for all workers, projections, metadata and link. Prove a wrong library or policy invalidates or fails.
- [x] #2 Keep all failures. Require the actual dependent program to run and unwind, inspect runtime and size, check transfers and independent symbol origin. No frozen-suite or production claim from a changed runtime.
- [x] #3 Use a clean GX10 checkout via lexer-replay/restore.sh and rebuilt pinned workers. Retain the unchanged GNU control and identical object comparisons. Require no readback of intermediate consumer objects or host linker. Pin the prior MIR mode and reject inherited overrides unless TASK-153 is complete before enabling cleanup.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Fuse the GPU7 output directly into the link input inside the same worker, using a single PIE1 message with selected archives. Hold prior LRM1 policy fixed, reject inline overrides. Separate indexed CPU, stock, GNU shared (object replay), GNU static Cargo and fused PIE cases. Include cold and resident costs.

E-66634adb preserves development failures. Fixed cleanup path resolution, restricted rustc tracking of RUSTC_GPU_PIE to executable crates (lexer publisher calls whole::emit), synchronized runtime uploads before nonblocking streams read them, checked exact archives and output through paired replay. Keep runtime and edit probes separate. Clean benchmark pending.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
467f12ae95 clean just program-linked E-681728f2 plus same clean checkout repeat E-c323c5c8. Both 332 attempts, 12 native no-ops, 32 native refusals, 188 consumer requests and 184 lexer requests. Matched CPU, profile, ELF, unwind and archive checks passed. H-85565c8a falsified 1.674/1.778x warm vs stock, 0.961/0.974x matching CPU. Lower-load repeat 194.120 vs 368.604 ms, cold 541.971 vs 380.549ms. GPU codegen to final AArch64 link stays resident, lexer metadata still returns to CPU. Shared experimental runtime, separate GNU shared object replay and ordinary static Cargo link. Not a suite pass.
<!-- SECTION:FINAL_SUMMARY:END -->
