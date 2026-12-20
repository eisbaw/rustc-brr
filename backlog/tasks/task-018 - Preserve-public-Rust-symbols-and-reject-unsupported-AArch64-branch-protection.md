---
id: TASK-018
title: Preserve public Rust symbols and reject unsupported AArch64 branch protection
status: To Do
assignee: []
created_date: '2026-12-20T19:50:00Z'
labels:
  - hardening
  - correctness
  - resident-mir
dependencies: []
priority: high
ordinal: 18000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
At bb9ade8 the driver identifies only explicit unmangled roots and may silently omit public Rust-ABI functions, including reachable non-generics with external linkage. The device selector also lacks AArch64 branch protection. Reproduce both against the pinned stock compiler, then reject unsupported requests before dispatch or provide parity. Keep ordinary Cargo metadata and mixed builds consistent.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Add a native object regression for #[inline(never)] pub fn api(x:u64)->u64{x+1} alongside a C export, both called and independent. Compare stock readelf global symbols and require matching GPU symbols and ABI or explicit failure with no object. Keep private helpers working.
- [ ] #2 Compare stock -Zbranch-protection=bti disassembly on GX10 and require the selected GPU path to honor the request or reject it explicitly before emitting. Test ordinary default compilation remains correct.
- [ ] #3 Pin these checks in executable tests and update supported contract docs. Re-run edited Cargo and O0/O3 native controls.
<!-- AC:END -->
