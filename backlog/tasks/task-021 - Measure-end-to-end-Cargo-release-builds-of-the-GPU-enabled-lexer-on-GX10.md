---
id: TASK-021
title: Measure end-to-end Cargo release builds of the GPU-enabled lexer on GX10
status: Done
assignee:
  - '@real'
created_date: '2026-12-20T20:09:00Z'
updated_date: '2026-12-20T20:29:00Z'
labels:
  - research
  - performance
  - cargo
dependencies:
  - TASK-013
  - TASK-020
priority: high
ordinal: 21000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
After achieving archive parity, measure what a Rust developer actually pays to compile the unmodified compiler benchmark with the mixed rustc_lexer dependency. This is the first frozen package with GPU work. Time ordinary Cargo through native link, not an object-only proxy. Exclude unsupported packages from claims and do not infer a suite speedup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Register a Hyp prediction before timing. Use pinned performance builds, the frozen corpus release protocol, empty targets and a balanced schedule with at least ten paired observations after warmup. Compare pristine LLVM, fork with opt-in unset, flat CPU, cold GPU and persistent immediate GPU for the same selected lexer function. Confirm expected console output and evidence of actual GPU member and symbol in each applicable build. Keep capture/profiling overhead outside timed trials.
- [x] #2 Provide a just recipe. Record per-mode wall time distributions, paired bootstrap ratios, service startup and memory, output sizes, unit and function coverage, sample data and hashes in Hyp. Separate the measured Cargo outcome from the synthetic scale results and explain any regression. Keep the docs accurate about what is supported and what remains experimental.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Pre-register GX10 Cargo prediction and balanced schedule. Prove inherited worker flags contaminate the existing harness and isolate them. Time matched clean release builds, verify every output and symbol, and capture raw samples in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
After TASK-017, do not let an inherited GPU_CLEANUP or GPU_BATCH_ORIGINAL_SELECTOR or RUSTC_GPU_RLIB alter benchmark labels. Explicitly scrub or record mode overrides before timing. Review also identified candidates/crate-batch/measure.py and tools/linked.py inheriting GPU_CLEANUP, so cover all timed comparisons via a shared helper as appropriate. Confirm with a regression test.

Prediction P-16e4cbf9 and experiment X-1ddc4ece registered before timing. A regression test reproduced shell override leakage into linked.py, then all ten tests passed after clearing six overrides across timed runs. Initial GX10 run cargo-timing-eykahvfr passed. Architecture review required rebuilding the flat worker via a recipe dependency. Repeat run cargo-timing-273e__a1 checks that change.

Two runs exited 0 with identical compiler and worker digests. Both reviewers GO after the flat dependency fix. QA nix-shell just e2e exited 0 and just test 10/10 passed. No broad sanitizer run on these harness changes. Hyp E-e086b7c8 and D-a98ab908 retain the methods, two manifests, raw samples, resource measurements, service events and result hashes.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Measured 110 clean release builds, including ten excluded warmups. One mixed lexer dependency of four packages. Warm GPU saved 288 and 311 ms relative to cold, with no speedup established over pristine LLVM. Latest medians were 384 ms pristine, 410 ms fork, 422 ms flat1, 713 ms cold and 399 ms warm. Keep LLVM as default. Reproduce with just cargo-timing after preparing the matched release builds and workers.
<!-- SECTION:FINAL_SUMMARY:END -->
