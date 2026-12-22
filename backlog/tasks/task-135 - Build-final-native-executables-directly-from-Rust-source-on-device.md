---
id: TASK-135
title: Build final native executables directly from Rust source on device
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:10:00Z'
labels:
  - research
  - wave14
  - native
  - linker
  - performance
dependencies:
  - TASK-132
  - TASK-134
priority: high
ordinal: 138000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-executable. E-164b291a shows that the post-worker tail and host prefix separately exceed the entire 10x budget. Extend the native resident source compiler to recognize ordinary fn main with an input-dependent computation and numeric output, analyze and compile all functions, resolve every call and write final AArch64 Linux executable bytes in the same submission. Use a scoped Rust subset with explicit limitations. No host MIR, host assembler, object caching or system link on the selected path.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compare final outputs and exit status to fresh pristine builds for two genuinely different programs, changed input and source edits. Check actual resolved branches, program headers, entry and code ownership. Missing callee and unsupported source must not publish.
- [x] #2 One raw-source upload and final executable result per unit. Verify trace, startup, footprint and times on GX10 with shared native CPU and GPU algorithms and CPU rustc. Disclose all runtime or linking policy differences.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Tail includes linking and Cargo. Isolate linker time before attributing gains specifically to linking. Require byte-identical final binaries from matched schedules, genuine computation from process inputs and a stated subset of runtime behavior. Test a wrong branch as a behavioral negative control.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-520a7ca1. Native SRC6 Linux executable from a single source upload. Warm large executable paired speedup 1.58x over matched single-core native, 364x over stock rustc with very different compiler and runtime. Startup-inclusive 4.98x stock and 0.046x CPU. Inventory loses to CPU. Custom argc and decimal print only, local mutable borrow rejected. CPU and CUDA final bytes match. No Cargo claim.
<!-- SECTION:FINAL_SUMMARY:END -->
