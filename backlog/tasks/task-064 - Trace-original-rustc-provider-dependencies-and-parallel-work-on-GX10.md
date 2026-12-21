---
id: TASK-064
title: Trace original rustc provider dependencies and parallel work on GX10
status: To Do
assignee: []
created_date: '2026-12-21T20:53:00Z'
updated_date: '2026-12-21T21:00:00Z'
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
- [ ] #1 Profile generic with itertools and derive-json with serde_core in pristine and disabled builds. Map provider calls to source and record caller, canonical key, thread, parent, wait, cache, crate and metadata edges. Report observation cost and unclassified work. Remove a real edge to prove detection.
- [ ] #2 Replay a joint schedule for whole analysis, backend and metadata boundaries, including work forced before each cut. Rank actual crate and root batches by available time. Register inputs, measured CPU work and feasible replacement budgets in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Start from TASK-063 mixed results. Isolate number of frontend jobs, queue ordering and backend independently, with matched flat CPU at each setting, real ready-work counters and charged costs. Run a small quick screen (a couple fresh targets) before extending any candidate. Trace current compiler/rustc_hir_analysis/src/lib.rs check_crate and rustc_interface/src/passes.rs run_required_analyses. Watch for queries forced by coherence before body visits and preserve the second coroutine pass before freezing definitions.
<!-- SECTION:NOTES:END -->
