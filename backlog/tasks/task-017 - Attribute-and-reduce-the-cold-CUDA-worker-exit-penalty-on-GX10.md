---
id: TASK-017
title: Attribute and reduce the cold CUDA worker exit penalty on GX10
status: Done
assignee:
  - '@cold'
created_date: '2026-12-20T19:45:00Z'
updated_date: '2026-12-20T20:24:00Z'
labels:
  - research
  - profiling
  - cuda
dependencies:
  - TASK-016
priority: medium
ordinal: 17000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-016 observed 105.7 ms median cold path after subtracting setup, launch and wait from worker wall, with a separate strace showing about 98 ms between final stdout and ELF file write by rustc. Distinguish CUDA context shutdown, process exit and remaining CPU validation/IPC before claiming cold startup alone explains the penalty.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Measure default and explicit legal cleanup variants on GX10, accounting for time through child exit and parent wait. Preserve error handling and verify no GPU allocations or processes leak.
- [x] #2 Repeat balanced linked sweep with fixed compiler and unchanged worker binaries for controls. Publish cold and persistent results with native checks and trace checksums in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Instrument cold shutdown via checked frees and optional CUDA reset. Compare single-binary cleanup variants with randomized blocked trials, process-exit accounting and CUDA leak checks. Run balanced native linked O0 and O3 sweeps with fixed workers, recording raw evidence and residuals.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-016. See Hyp E-5d747e0d and D-f78023f2 for strace, CUDA and per-trial observations. Cold exit gap includes 50.54 ms in wait4. One-shot setup includes input and H2D. Avoid summing overlapping device and host times.

TASK-015 added optimized O3 lowering and TASK-020 now records the matched candidate identity. For the repeat sweep, preserve default O0 and allow an O3 sweep flag throughout capture, compilers and mutation. Run an additional matched O3 sweep with 8 frontend jobs on the same binaries. Separate the verified O3 LLVM/warm and fixed CPU8/warm linked ratios at 4096 exports from the cold shutdown diagnostics. O3 previously has byte and native checks but no large linked timing. The synthetic --emit=obj path omits LLVM metadata costs on the fork and cannot support suite claims. Prefer reusing the normal scale harness.

Registered H-e3a5252f, P-f7e8b123 and X-f3fbc8a7 before measurements. New CLI flags rejected before implementation with exit 2. Invalid GPU_CLEANUP explicitly fails without output. GX10 strace and Compute Sanitizer checked identical 4096-export O0 requests on the same worker across the three modes. All six objects matched. Memcheck and full leak checks reported zero errors and zero leaked allocations in every mode. Separate traces showed about 101 ms between the last default stdout write and object file write, compared with about 7.5 ms for explicit reset modes. Traces and sanitizer runs are excluded from timing.

QA and architecture GO. Local nix-shell just e2e three smoke and just test 9/9 exit 0. GX10 worker, flat and batch builds, O0 cleanup sweep and O3 sweep all exit 0. All 906 linked objects passed six calls per export and eight mutations were detected. Worker hashes matched across sweeps. Explicit reset moves the exit cost, with neither linked interval excluding one. Retain the default cleanup. In other harnesses unset GPU_CLEANUP before timing. Persistent service startup excluded from warm latencies. No claim for Cargo or whole-suite performance.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-e3a5252f supported by E-65428ee8. Median 101.19 ms in reset, 102.78 ms paired tail reduction. Default/reset linked ratio 0.986 [0.954,1.008]. E-7c14c11b on 4096 O3 exports reports 1.566 [1.500,1.718] LLVM/warm GPU and 0.958 [0.946,1.051] flat CPU8/warm GPU. D-bd68c2e4 holds samples, traces by SHA256, sanitizer reports and compiler identities.
<!-- SECTION:FINAL_SUMMARY:END -->
