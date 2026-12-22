---
id: TASK-141
title: Remove repeated rustc target discovery from the native Cargo critical path
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:19:00Z'
updated_date: '2026-12-22T08:24:00Z'
labels:
  - research
  - wave14
  - performance
  - native
  - cargo
dependencies:
  - TASK-136
priority: high
ordinal: 144000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-a4034940 measured 47.75 ms before the first device request in a 57.13 ms build. Use candidates/target-discovery as an independent experiment. Answer only Cargo toolchain and target probes from the live service toolchain identity, never source compilation or application artifacts. Compare unchanged Cargo with CPU, stock, previous GPU and new GPU. Charge probe discovery to first service startup. Preserve frozen eight-bin workload.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Check exact version, target and configuration probe commands against the pinned stage1 binary. Reject changes to worker, descriptor, compiler or flags. Same native replies, clean builds and no hidden application input.
- [x] #2 Pair at least five empty-target builds for matched CPU and GPU with and without shared probe discovery. Measure stock, command timing, service setup, startup-inclusive cost, request span and true device overlap separately. Identify the wall-time gain attributable to GPU execution.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Keep TASK-136 original build as control with opt-in caching of pinned source-free probes only for this candidate. Charge first use to cold time. Late application flags and stale probes must fail closed. No caching of source or generated output.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-9fab244c. GX10 clean warm Cargo median GPU 57.52 to 25.74 ms after reuse of source-free toolchain replies. 2.259x paired. CPU with same reuse 27.69 ms. GPU-specific 1.088x with 3 wins of 5. Stock 1433 ms with 55.58x paired ratio heavily affected by compiler/runtime policy. Cold GPU 447 ms vs 64 ms CPU and 1417 ms stock. Trusted fixed tool environment per service. Probe output and rejection cases passed.
<!-- SECTION:FINAL_SUMMARY:END -->
