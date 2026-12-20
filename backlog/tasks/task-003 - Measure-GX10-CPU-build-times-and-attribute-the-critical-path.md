---
id: TASK-003
title: Measure GX10 CPU build times and attribute the critical path
status: To Do
assignee: []
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:39:00Z'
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
- [ ] #1 Store raw samples, failures, metadata and checksums. Report per-case medians, spread, CPU and peak memory.
- [ ] #2 Calculate critical-path headroom without double counting. Split MIR queries, mono collection, LLVM, object output, build scripts and link time. Bound unknown time.
- [ ] #3 Record evidence for Hyp X-c37a35fe and unexplained observations. Identify where 2x and 5x are possible at zero GPU cost.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-001. Use benchmarks/README.md and tools/corpus.py for cases(), build_command(name, profile), build_env(absolute_target), edit(work, name, scenario), check_output(). Run just prepare once per host before any timed cargo --frozen commands. Build each package separately. Record the input fingerprint and source identity. The compiler workload is rustc_lexer, not bootstrap.

Forward-carried from TASK-001 review. Record effective Cargo settings including config overrides, and check release outputs separately alongside dev. Reject edited trials whose rebuilt artifact set differs from exactly the binary for leaf or exactly bench_input and the binary for public. The corpus driver intentionally checks dev correctness only.

Forward-carried from TASK-002 and TASK-012: sync changed tools, Justfile, shell.nix, benchmarks to gx10:topics/rust_gpu_accel and then run just pin-inputs locally. Use control.preflight() in tools/ once per experiment on GX10, archive its full metadata and include source_sha256, sysroot_sha256, corpus_sha256 and tools_sha256 references per sample. Set RUSTC to returned absolute rustc path for builds. Nix shell provides libz. runs/measureme/target/release/{summarize,crox} already built. Use summarize summarize --json FILE.mm_profdata. Perf restricted on host. Keep RUSTC and diagnostic flags outside primary samples unless matching control invocation.
<!-- SECTION:NOTES:END -->
