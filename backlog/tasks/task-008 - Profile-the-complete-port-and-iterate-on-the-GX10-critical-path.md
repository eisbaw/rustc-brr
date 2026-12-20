---
id: TASK-008
title: Profile the complete port and iterate on the GX10 critical path
status: Done
assignee:
  - '@profile'
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:25:00Z'
labels:
  - profile
  - resident-mir
  - gx10
dependencies:
  - TASK-007
references:
  - PRD.md
priority: high
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test Hyp X-e243d0f9. Measure the unrefined port first. Correlate host traces and GPU timelines, including queueing, startup, memory traffic, divergence, spills, tail functions, object assembly and link.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Report paired end-to-end results, generated code quality, resource use and coverage versus control. Separate cold and warm runs.
- [x] #2 Record the largest measured bottleneck, make a targeted change, rerun paired trials and correctness checks. Keep null results and unexplained data in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Preregister balanced cold CPU, fresh GPU and persistent immediate GPU trials on the three- and sixteen-function workloads. Include common Rust caller compilation plus native linking and paired runtime quality. Verify outputs, hardware/host traces, and worker fingerprints. Record raw evidence in Hyp and forward limitations.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-007. E-5825dcb3 records 32/32 ordinary Cargo output rejections and the validated mixed Cargo CLI. Profile the supported scalar kernels only with fully disclosed CPU work and startup. No whole-suite speedup exists yet. After syncing use local just pin-inputs and GX10 just worker then control.preflight() and control.verified_worker(). New CUDA source digest covers worker.cu and *.hpp, including the header-only lowerer shared with CPU.

Forward-carried from TASK-010. For warm measurements use just batch, export GPU_BATCH_SOCKET in private directory, runs/batchd 1 0, wait ready, RUSTC_GPU_BACKEND absolute runs/batch-client. Use matched performance fork runs/candidate/rust/build/host/stage1/bin/rustc. See candidates/crate-batch/README.md and Hyp E-8a6117ed. Startup ~196ms, warm pilot object ~27ms. This only compares GPU submission strategies.

Forward-carried from TASK-009. Hyp E-997e050a, runs/flat-0unkm7pn: upstream rustc remains faster than flat CPU and immediate GPU in both object builds (22.25 ms pilot, 22.52 ms tree). Keep this control. FLAT_THREADS=1 on pilot or 8 on tree was fastest CPU in isolated replay; each flat-worker process starts fresh for full compiles. See candidates/flat-cpu/compare.py. Retain the distinct prestarted GPU measurement.

Run just linked after just pin-inputs with the performance compiler and both GPU binaries prepared. TASK-010 supplies immediate dispatch, the intervention chosen from the cold CUDA startup measured in TASK-006. The service is alive throughout paired trials even during fresh process measurements. The driver and link are CPU in every mode. Aggregate Nsight durations do not measure warp divergence or identify individual tail functions.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 runs/linked-dz6yu7jr, Hyp E-746896aa and R-7adafaeb. just linked exit 0 on 72 timed through-link builds and 6 warmups including 500000 native calls per build. Checksum mutation rejected exit 1. Independent Nsight traces of both optimized workloads matched noninstrumented objects. Warm service cut fresh wall time by 3.19x and 3.18x, but both LLVM/warm confidence intervals include unity. Generated code ran 7.85x and 13.53x slower than LLVM, TASK-015. Ordinary Cargo unsupported, no suite speedup claim. hyp check exit 0, 38 objects. QA reported just e2e exit 0.
<!-- SECTION:FINAL_SUMMARY:END -->
