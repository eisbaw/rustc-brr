---
id: TASK-031
title: Analyze real MIR control flow across the entire Cargo suite on GPU
status: To Do
assignee: []
created_date: '2026-12-20T21:55:00Z'
labels:
  - wave2
  - gpu
  - real-rust
  - mir
dependencies:
  - TASK-022
priority: high
ordinal: 31000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/mir-graphs. Expand real Rust analysis beyond scalar code generation with a data-parallel analysis on the complete captured MIR function graph population. Use the real per-body CFGs collected from all five workloads in TASK-022. A shadow analysis does not count as GPU emission.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run a useful nontrivial middle-end analysis such as immediate dominators across real CFGs using GPU parallelism inside and between bodies. Compare every reachable block with independent CPU results, cover loops, diamonds, exceptional/unreachable blocks and a deliberately corrupted result. Record bodies, crates, block count and every exclusion.
- [ ] #2 Profile packing, transfer, compute, download and critical-path potential against an efficient CPU implementation. Keep replay, shadow mode and end-to-end effects distinct. Supply a reproducible GX10 command, inputs, checksums and Hyp verdict.
<!-- AC:END -->
