---
id: TASK-154
title: Prove the real AArch64 link inputs and profile a shared runtime control
status: To Do
assignee: []
created_date: '2026-12-22T10:10:00Z'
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
- [ ] #1 Produce an independently executable native program using actual GPU lexer and GPU7 consumer objects, built unicode_xid, original allocation behavior and unmodified benchmark. Trace every import and shared object to an input. Reject mismatched toolchain or missing dependency. Preserve failure evidence if dynamic linking is impossible.
- [ ] #2 Compare clean static and shared system link wall, launch, output, panic and sizes. Include unseen Unicode and dependency inputs. Mark object replay separately from a build. Never use a previously linked application, host relocation map or prepared benchmark object as a compiler input to a fresh build.
<!-- AC:END -->
