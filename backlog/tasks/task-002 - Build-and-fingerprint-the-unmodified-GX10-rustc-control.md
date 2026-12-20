---
id: TASK-002
title: Build and fingerprint the unmodified GX10 rustc control
status: Done
assignee:
  - '@control'
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:45:00Z'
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
- [x] #1 Record source, bootstrap settings, sysroot, LLVM, Cargo, linker and host details. Verify no GPU changes or debug assertions in timing builds.
- [x] #2 Compile, link and execute a native AArch64 fixture. Confirm second build reuses artifacts.
- [x] #3 Retain a rebuild manifest. Verify the profiler works on that exact compiler.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Rebuild isolated stage 1 with matching settings, fix the Nix runtime library path, record hashes and host details, then verify native execution and measureme decoding.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
CI LLVM requires Nix zlib at execution. Initial stage1 loading failed, then succeeded after setting LD_LIBRARY_PATH. Preserve this dependency in shell.nix. The unmodified fork and isolated control hash to a5c361ec2ef022fa04485a71b0bd02b99c57d784c5c96371f1659b9d2db0c573. Explicit debug-assertions=false, lto=off, incremental=false and optimize=true. Supplying RUST_BOOTSTRAP_CONFIG now fails, exit 1.

Correction from TASK-003. The native fixture passed but stage 1 library/std alone omitted proc_macro and failed derive-json. Build the full library target before measurements. TASK-003 updates the bootstrap and preflight checks accordingly.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 just control and just preflight exited 0. Unmodified 520023de9 stage1 Rust 1.103.0-dev LLVM 23.1.8 on aarch64, cargo 1.99.0, GNU ld 2.46. Reused optimized compiler 0.23s and std 0.01s without recompilation. runs/control/preflight.json records exact settings, tool versions and sysroot SHA256 bb1cb1fb019182764981bde393646c45c1f7c0cee5e916838a6f67f46013d42d. AArch64 smoke executed with 100 and printed 5050, exit 0. measureme summarize decoded 136406 bytes of JSON in runs/control/probe/unknown-crate-0600266.json. QA reported native just e2e exit 0. Timings deferred to TASK-003.
<!-- SECTION:FINAL_SUMMARY:END -->
