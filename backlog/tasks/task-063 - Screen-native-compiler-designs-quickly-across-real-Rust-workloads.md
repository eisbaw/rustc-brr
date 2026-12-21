---
id: TASK-063
title: Screen native compiler designs quickly across real Rust workloads
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:37:00Z'
updated_date: '2026-12-21T20:57:00Z'
labels:
  - wave4
  - performance
  - screen
dependencies:
  - TASK-056
priority: high
ordinal: 66000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User favors performance-driven exploration with many candidates and minimal proof cases. Build a reusable short GX10 shootout in candidates/performance-screen, plus a separate small folder for each approach. Compare original rustc scheduling, query locality, native GPU backend and source, mixed CPU/GPU policies, linker and service strategies. Include approaches that change compiler execution rather than only varying one numerical setting. The goal is to identify where to invest, not to make a suite claim. No Wasm or repeated long confirmation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Implement at least six genuinely distinct executable strategies, including native CUDA, host rustc and combined designs. Use existing whole-compiler modes and add new policies for bottlenecks in E-c230042b. Record in Hyp which inputs exercise which path and the expected costs. Keep options isolated.
- [x] #2 Run a short performance screen on GX10. Require a small set of correct outputs and actual GPU receipts where selected. Use fresh Cargo targets, common resource limits and comparable controls. Measure warm and startup separately, log rejections and all timings. Distinguish quality and release-policy changes. Rank candidates without a 2× claim and propose high-value next trials.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Run GPU7 whole MIR through the same optimizer, allocator and ELF kernels with two data layouts and serial, independent and grouped stage scheduling. Screen matched objects and native execution alongside short original compiler Cargo policy probes on GX10. Preserve all trials and limits.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Latest user steering, prioritize these actual design differences over a generic flag sweep. (1) pointers versus indices in device-side Rust IR with all stages included, different data structures behind the same accessors, include relocation and footprint. (2) multiple translation units concurrently with whole pipelines per unit. (3) a single launch per stage grouping blocks from multiple independent translation units, sharing native compiler code with isolated crate descriptors. Use real GPU7 Rust MIR → complete ELF, retain data on CUDA through all stages. Run the cross product of direct indices vs device pointers with serial, independent streams and shared stage grids and consider size-bucketed, interleaved or graph-captured variants. Distinguish a GPU7 native stage from LLVM's C++ passes. Require identical whole native objects on a handful of different representative units against the existing single pipeline and basic linked execution. Report device, setup/packing, transfer, batched wall and throughput. Distinguish offline replay from natural Cargo. Add small clean Cargo performance probes on real graphs for multiple promising execution policies. No long test matrices. Prefer many fast experiments. Maintain separate folders per design.

Final GX10 runs/performance-screen-8qqin5we and ranked-screen-k6g3b3me passed. Hyp H-260062bd, E-da1028cc and E-6b180786 include raw captures, timings and a matched paired probe. Separate negative mutation rejected an altered ELF. Discarded historical reference replies that differed from the current single compiler. Current references agree with flat CPU and linked execution.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Implemented two native GPU7 addressing modes and four schedules across full resident MIR to ELF with separate replay and ten-policy Cargo screening. Concurrent streams lead on five ready inputs, compact stages on twenty copies. No natural overlap in compiler or generic. The ranked flat CPU control is at least competitive. Feed query, live grouping and startup decisions to TASK-058. No 2× build or runtime quality claim.
<!-- SECTION:FINAL_SUMMARY:END -->
