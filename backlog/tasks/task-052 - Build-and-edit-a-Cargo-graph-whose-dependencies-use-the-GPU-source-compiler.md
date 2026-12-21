---
id: TASK-052
title: Build and edit a Cargo graph whose dependencies use the GPU source compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T16:05:00Z'
labels:
  - wave4
  - whole-crate
  - journey
  - cargo
dependencies:
  - TASK-051
priority: high
ordinal: 53000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Exercise candidates/source-cargo from a fresh restore. Move the frozen compiler graph’s Unicode dependency to the source entry while retaining whole GPU compilation of rustc_lexer. Use a second 16-library source graph for concurrency.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 One unchanged Cargo build must compile the registry pair, verify both physical submissions and run ASCII and Unicode probes. On the separate graph, run all 8192 functions with genuine Rust imports. Keep a single context and compare object bytes with serialized execution. Show every CPU metadata operation.
- [x] #2 Verify clean restore, no-op, leaf and public API edits against clean controls. Include a same-path worker replacement and a deliberate stale interface. Time cold startup through shutdown, warm service, queue and generated program quality on GX10. Preserve all failures in Hyp.
- [x] #3 The frozen patches leave registry crates fresh. In the generated graph edit a selected source library privately, then break its public signature and require an unchanged stock client to reject it. Repair the client and match clean controls. Reconcile nonces only for dirty selected units and require none for fresh units. Replace the server behind an unchanged client, track identity or refuse stale reuse. Record bundle, sysroot and worker digests.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Unify source and indexed driver selection. Track worker identity. Verify frozen and generated graphs with cold, concurrent and serialized GX10 executions, dirty and fresh receipts, independent clients and native traps. Record observations in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-049 review. With RUSTC_GPU_SOURCE_RLIB set, an unnamed rustc --print=sysroot may be rejected because rustc represents absent input as an empty file path. Check has_input in the unnamed-file guard before broadening support. Keep real file probes and implicit-name compiles from silently falling through to host parsing. Also track changes to conflicting selectors, worker and service identity in dep-info. Check stale archive behavior after failed rebuild.

TASK-051 fork 50a9d3378c. Set RUSTC_GPU_SOURCE_BUNDLE to an absolute path for candidates/source-unicode/slice.tmpl and RUSTC_GPU_SOURCE_RLIB=unicode_xid without REQUIRE for a mixed graph, use fork default metadata target. GPU symbols g32<scope>_char_bool_is_xid_start and _continue, dynamic scope bound to complete source bundle. No CPU copies for hinted methods. Reuse source-unicode/check_unicode.py inspect and raw. SRC4 reserves 24 slots but 11 actual ELF symbols. Counts and kernel names in Nsight use frame, lex_files, resolve_modules, lower_bundle, optimize, lower_memory, plan, write_object, publish. Track conservative dep-info for all bundled siblings and template alongside actual device active mask API4. Check preflight and --print guards. Keep compiler graph selector for rustc_lexer only on wide path.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Fork 3438988996. See candidates/source-cargo and Hyp E-50801f5c, E-1c3d2d02. GX10 just source-cargo exit 0 runs/source-cargo-05e5dhgb with verified bundle restore. Both physical registry requests, independent Unicode and ASCII traps, generated normal imports and all 8192 values, dirty and fresh unit accounting, private and public edits, separate stock consumer, server replacement and negative controls passed. Generated warm 3.226× stock [3.122,3.323], 1.476× matched [1.464,1.530]. Frozen compiler warm 1.269× stock [1.198,1.425], diagnostic cold 551 vs 369 ms. Runtime quality failed both. Whole suite and flat CPU unmeasured here. Legacy frozen and SRC1 service checks exit 0, no CUDA algorithm changes or sanitizer reruns. QA and architecture GO.
<!-- SECTION:FINAL_SUMMARY:END -->
