---
id: TASK-009
title: Build flat-cpu to isolate the effect of GPU execution
status: Done
assignee:
  - '@flatcpu'
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:21:00Z'
labels:
  - alternate
  - flat-cpu
dependencies:
  - TASK-004
references:
  - PRD.md
priority: medium
ordinal: 9000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test Hyp X-7f3d07e9 in candidates/flat-cpu. Use the same transformations and layout on multicore CPU, with an independent scheduler. Coordinate fixture definitions with the primary port.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Match semantics and quality, prove output against the same oracle and record worker scaling.
- [x] #2 Compare both conversion-inclusive and execution-only costs. Retain the faster CPU baseline when evaluating hardware gains.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Share packed MIR, optimization and emission. Schedule independently on bounded CPU workers. Run native oracle and byte comparisons. Capture paired object-build costs against control and warm GPU, plus repeated execution-only timing on identical MIR and record evidence in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Four-thread worker passed 136 native cases, four edges and four rejection checks on GX10. Scale inputs are the three-definition pilot and a 16-definition tree within the single-export wire limit. Control is matched release rustc and warm GPU dispatch uses batchd 1 0.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 just flat-test exit 0. OpenMP static teams share the pilot compiler passes, using reverse liveness iteration. CPU oracle passed 136 cases, 4 CALL26 edges and 4 explicit rejections. Mutation expected 3 vs 4 exited 1. Two matched input cases, 144 timed builds plus warmups, byte parity for all CPU/GPU flat implementations and 136 linked comparisons to LLVM. Upstream LLVM fastest object control, 22.25 ms pilot and 22.52 ms tree. Warm GPU 26.26/28.44 ms, execution-only 42.91/110.50 µs vs CPU best 0.96/3.20 µs. See Hyp E-997e050a and run R-94c1891d for scope and checksums. TASK-014 tracks the multi-export sweep. hyp check exit 0. QA reported native just e2e exit 0.
<!-- SECTION:FINAL_SUMMARY:END -->
