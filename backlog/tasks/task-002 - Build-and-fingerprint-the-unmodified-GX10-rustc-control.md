---
id: TASK-002
title: Build and fingerprint the unmodified GX10 rustc control
status: To Do
assignee: []
created_date: '2026-12-20T18:19:00Z'
labels:
  - baseline
  - gx10
dependencies:
  - TASK-001
references:
  - PRD.md
priority: high
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build a performance control from the pinned upstream tree in an isolated output directory using x.py outside Nix builds. Retain the dev compiler cache.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Record source, bootstrap settings, sysroot, LLVM, Cargo, linker and host details. Verify no GPU changes or debug assertions in timing builds.
- [ ] #2 Compile, link and execute a native AArch64 fixture. Confirm second build reuses artifacts.
- [ ] #3 Retain a rebuild manifest. Verify the profiler works on that exact compiler.
<!-- AC:END -->
