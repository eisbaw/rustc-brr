---
id: TASK-046
title: Harden the complete compiler and reproduce the GX10 workflow
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - hardening
  - verification
dependencies:
  - TASK-044
  - TASK-045
priority: high
ordinal: 46000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Audit the stabilized compiler and measurement paths. Include deferred review findings, corrupted inputs, stale receipts, register pressure, lifetimes, ABI, compilation errors, cancellation and reproducibility. No persistent format or public ABI freeze is intended in this experimental wave. Recheck target identity beyond llvm_target for non-GNU systems, regressions in the explicit LLVM pipeline guards and missing downstream LTO bitcode. Require a clear unsupported outcome wherever the selected path cannot honor the options.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use seeded differential Rust programs, deliberate corruption, CUDA memory, synchronization and race checks plus the native regression gates. Reproduce and correct confirmed defects and preserve failing cases.
- [ ] #2 Restore a clean compiler checkout from the bundle, verify published recipes and claims against artifacts and remeasure any affected confirmation. Record exact coverage and remaining limits in Hyp.
<!-- AC:END -->
