---
id: TASK-031
title: Analyze real MIR control flow across the entire Cargo suite on GPU
status: Done
assignee:
  - '@cfg'
created_date: '2026-12-20T21:55:00Z'
updated_date: '2026-12-20T23:00:00Z'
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
- [x] #1 Run a useful nontrivial middle-end analysis such as immediate dominators across real CFGs using GPU parallelism inside and between bodies. Compare every reachable block with independent CPU results, cover loops, diamonds, exceptional/unreachable blocks and a deliberately corrupted result. Record bodies, crates, block count and every exclusion.
- [x] #2 Profile packing, transfer, compute, download and critical-path potential against an efficient CPU implementation. Keep replay, shadow mode and end-to-end effects distinct. Supply a reproducible GX10 command, inputs, checksums and Hyp verdict.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Validate all archived graphs, replay GPU dominators in batches and per unit against CPU Lengauer-Tarjan, verify edge cases and corrupted output, profile and record Hyp verdict.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Red validator absent initially. Local tests 25/25, e2e 3/3 twice on different CUDA versions and both parallel reviews GO. GX10 just mir-graphs passed all 9810 CFGs / 110350 blocks plus 114 synthetic graphs including 2 unreachable vertices and intentional mutation exit 2. First replay runs/mir-graphs-v3erpemd found 92-predecessor serde_derive outlier, final runs/mir-graphs-qsod3u66 used warp joins with pointer doubling. Final just worker batch flat preflight exited 0 after pin. TASK-029 sanitizer inputs runs/dom runs/mir-graphs-qsod3u66/{checks,real}.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Hyp H-48af167c and D-9af1c080 capture both versions and all samples. Warm GPU replay 1.306× over CPU aggregate, sum of per-unit medians 2651 vs 1968 us. Analysis only. No Cargo gain claimed.
<!-- SECTION:FINAL_SUMMARY:END -->
