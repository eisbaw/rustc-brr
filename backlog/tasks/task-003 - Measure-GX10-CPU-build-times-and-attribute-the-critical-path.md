---
id: TASK-003
title: Measure GX10 CPU build times and attribute the critical path
status: Done
assignee:
  - '@codex'
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:51:00Z'
labels:
  - baseline
  - profile
  - gx10
dependencies:
  - TASK-002
  - TASK-012
references:
  - PRD.md
priority: high
ordinal: 3000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Run the frozen matrix on GX10. Collect wall times without instrumentation, then separate Cargo traces, rustc self-profiles, LLVM timings and host counters.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Store raw samples, failures, metadata and checksums. Report per-case medians, spread, CPU and peak memory.
- [x] #2 Calculate critical-path headroom without double counting. Split MIR queries, mono collection, LLVM, object output, build scripts and link time. Bound unknown time.
- [x] #3 Record evidence for Hyp X-c37a35fe and unexplained observations. Identify where 2x and 5x are possible at zero GPU cost.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Run 250 fresh offline GX10 samples against the preflighted control and preserve resource usage and output checks. Separately collect Cargo dependency and rustc/LLVM traces. Compute overlap-aware critical-path bounds and record raw evidence and limits in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-001. Use benchmarks/README.md and tools/corpus.py for cases(), build_command(name, profile), build_env(absolute_target), edit(work, name, scenario), check_output(). Run just prepare once per host before any timed cargo --frozen commands. Build each package separately. Record the input fingerprint and source identity. The compiler workload is rustc_lexer, not bootstrap.

Forward-carried from TASK-001 review. Record effective Cargo settings including config overrides, and check release outputs separately alongside dev. Reject edited trials whose rebuilt artifact set differs from exactly the binary for leaf or exactly bench_input and the binary for public. The corpus driver intentionally checks dev correctness only.

Forward-carried from TASK-002 and TASK-012: sync changed tools, Justfile, shell.nix, benchmarks to gx10:topics/rust_gpu_accel and then run just pin-inputs locally. Use control.preflight() in tools/ once per experiment on GX10, archive its full metadata and include source_sha256, sysroot_sha256, corpus_sha256 and tools_sha256 references per sample. Set RUSTC to returned absolute rustc path for builds. Nix shell provides libz. runs/measureme/target/release/{summarize,crox} already built. Use summarize summarize --json FILE.mm_profdata. Perf restricted on host. Keep RUSTC and diagnostic flags outside primary samples unless matching control invocation.

GX10 runs/cpu-v1 exited 1 after the first four workloads. derive-json release warmup failed E0463 because the stage1 control built library/std only. Retained failed outputs and logs, changed both bootstraps to build library, and started a complete independent rerun. No v1 timing accepted.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 cpu-v2 exited 0 after rebuilding the full stage 1 library. CPU-v1 had failed at derive-json warmup and was fully excluded. Collected 250 timings in 25 cells and 25 warmups. Separate default and LLVM profiles for all five release packages. Verified all five compatibility cases on corrected control. Three local replay tests pass after two red regression cases. QA reported just e2e exit 0. See Hyp E-4751c3d1, E-940d5bda and R-1d1e0bc5. Selected phases model 1.35x fixed-order suite speedup with zero GPU cost. This does not establish a hard ceiling. Linux perf blocked so CPU and peak RSS are wait4 accounting. No GPU measurements included.
<!-- SECTION:FINAL_SUMMARY:END -->
