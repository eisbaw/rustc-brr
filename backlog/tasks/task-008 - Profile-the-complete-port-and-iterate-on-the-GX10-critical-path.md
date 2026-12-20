---
id: TASK-008
title: Profile the complete port and iterate on the GX10 critical path
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:21:00Z'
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
- [ ] #1 Report paired end-to-end results, generated code quality, resource use and coverage versus control. Separate cold and warm runs.
- [ ] #2 Record the largest measured bottleneck, make a targeted change, rerun paired trials and correctness checks. Keep null results and unexplained data in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-007. E-5825dcb3 records 32/32 ordinary Cargo output rejections and the validated mixed Cargo CLI. Profile the supported scalar kernels only with fully disclosed CPU work and startup. No whole-suite speedup exists yet. After syncing use local just pin-inputs and GX10 just worker then control.preflight() and control.verified_worker(). New CUDA source digest covers worker.cu and *.hpp, including the header-only lowerer shared with CPU.

Forward-carried from TASK-010. For warm measurements use just batch, export GPU_BATCH_SOCKET in private directory, runs/batchd 1 0, wait ready, RUSTC_GPU_BACKEND absolute runs/batch-client. Use matched performance fork runs/candidate/rust/build/host/stage1/bin/rustc. See candidates/crate-batch/README.md and Hyp E-8a6117ed. Startup ~196ms, warm pilot object ~27ms. This only compares GPU submission strategies.

Forward-carried from TASK-009. Hyp E-997e050a, runs/flat-0unkm7pn: upstream rustc remains faster than flat CPU and immediate GPU in both object builds (22.25 ms pilot, 22.52 ms tree). Keep this control. FLAT_THREADS=1 on pilot or 8 on tree was fastest CPU in isolated replay; each flat-worker process starts fresh for full compiles. See candidates/flat-cpu/compare.py. Retain the distinct prestarted GPU measurement.
<!-- SECTION:NOTES:END -->
