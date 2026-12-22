---
id: TASK-154
title: Prove the real AArch64 link inputs and profile a shared runtime control
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:18:00Z'
labels:
  - research
  - wave17
  - native
  - linker
  - controls
dependencies:
  - TASK-151
priority: high
ordinal: 157000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/program-runtime. E-9e2d9aaa puts the system linker alone above the 10x budget. Capture all actual objects for the original compiler package on GX10. Inventory runtime exports, CRT start, allocators, dependencies, version bindings and unwind requirements. Try a stock system link with pinned shared Rust std under the same runtime contract before designing GPU layout. If the distributed shared library lacks exports, evaluate a reusable shared runtime built from pinned sysroot archives alone. Charge construction separately and also include it in first-use cost.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Produce an independently executable native program using actual GPU lexer and GPU7 consumer objects, built unicode_xid, original allocation behavior and unmodified benchmark. Trace every import and shared object to an input. Reject mismatched toolchain or missing dependency. Preserve failure evidence if dynamic linking is impossible.
- [x] #2 Compare clean static and shared system link wall, launch, output, panic and sizes. Include unseen Unicode and dependency inputs. Mark object replay separately from a build. Never use a previously linked application, host relocation map or prepared benchmark object as a compiler input to a fresh build.
- [x] #3 Hash the Nix-wrapped linker and its underlying tool, startup objects, sysroot, loader, allocator and actual loaded libraries in a fresh process outside the build tree with LD_LIBRARY_PATH removed. Reject missing or substituted libraries. Use the separate forced panic after input with one cleanup marker. If both runtime options fail, record evidence, static feasibility and downstream blockers in place of positive outputs.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Start from verified TASK-150 physical GPU objects and matching cleanup variant as a supplementary object replay. Check the original .so allocator exports and four compiler-generated allocator shims. Use an isolated new link output per trial. No previous application image used for linking.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-a7dc4c69 supports H-041d21e3. Real AArch64 application and cleanup objects with original lexer and dependencies link under pinned shared std via four allocator imports and one GOT address pair. 60/60 static and 27/29 shared strong imports verified. Substitution rejected. GNU shared link paired speedup 1.448x then 1.130x including adaptation but launch time varies. 151840 vs 617944 bytes, libstd.so adds 1833592 bytes. Independent object replay only. Native GPU final link remains TASK-155.
<!-- SECTION:FINAL_SUMMARY:END -->
