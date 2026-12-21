---
id: TASK-064
title: Trace original rustc provider dependencies and parallel work on GX10
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-21T22:05:00Z'
labels:
  - wave5
  - research
  - profiling
  - rustc
dependencies:
  - TASK-058
  - TASK-063
priority: high
ordinal: 67000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/query-schedule. E-c230042b estimates 1.152× if LLVM work disappears. Reuse earlier traces. Measure when analysis first runs, how many bodies are ready and what limits the critical path. Keep tracing separate from latency. Use short performance screens and one or two proof examples per candidate in this wave. Keep pristine rustc untouched. Use its standard profile and a separate instrumented sibling at the same pin for provider dependencies that are missing. Record missing signals and instrumentation cost.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Profile generic with itertools and derive-json with serde_core in pristine and disabled builds. Map provider calls to source and record caller, canonical key, thread, parent, wait, cache, crate and metadata edges. Report observation cost and unclassified work. Remove a real edge to prove detection.
- [x] #2 Replay a joint schedule for whole analysis, backend and metadata boundaries, including work forced before each cut. Rank actual crate and root batches by available time. Register inputs, measured CPU work and feasible replacement budgets in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-f5e08cde. Recover provider edges and observed body concurrency from GX10 traces. Measure selected and broader semantic, metadata and backend replacements with a joint schedule, retaining unknowns. Keep trace overhead outside latency measurements.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Start from TASK-063 mixed results. Isolate number of frontend jobs, queue ordering and backend independently, with matched flat CPU at each setting, real ready-work counters and charged costs. Run a small quick screen (a couple fresh targets) before extending any candidate. Trace current compiler/rustc_hir_analysis/src/lib.rs check_crate and rustc_interface/src/passes.rs run_required_analyses. Watch for queries forced by coherence before body visits and preserve the second coroutine pass before freezing definitions.

E-50adcb4d with data D-714d19fb. GX10 runs/query-schedule-qoqhq6eg stock and disabled. Original opt-in rustc query-provider, keys, blocked and hit events present in both compilers. Invocation IDs and display paths within each trace, parent inferred on the same thread. CPU timing includes 1072/2772 ms bare vs 1483/3600 ms stages, 3737/3523 ms with detailed query logging. Observed typeck, MIR build and borrow provider graph: itertools 3358 nodes, 3619 edges and widths 1033/1294/1031. serde_core 7123 nodes, 6971 edges and widths 2495/2335/2289/4. Removed edge detected on all four graphs. Cross-thread causality and cache hits without producers not recovered, widths optimistic. Zero-cost deletion of full required_analysis plus backend and metadata in just itertools gives 3.109× ceiling with 264 ms remaining headroom. Just serde_core 1.000× for derive-json. Trace stage profiles are separate from timing. QA and architecture GO on experimental scope.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Recorded per-provider graphs, overhead, missing signals, source sites and joint critical-path estimates on both release compilers. Projected waves are for layout research only.
<!-- SECTION:FINAL_SUMMARY:END -->
