---
id: TASK-048
title: Measure the cost of the remaining CPU compiler work and verify native quality
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T14:54:00Z'
labels:
  - wave4
  - whole-crate
  - evidence
  - profiling
dependencies:
  - TASK-047
priority: high
ordinal: 49000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-f623f2c0 limits the current policy to a modeled 1.148× even if both selected units vanish. E-3030dbb9 and E-07e58f87 leave CPU timing noise and a 43.39× Adler runtime regression to explain. Build candidates/coverage-model from the pinned five graphs, service timeline and checked native clients. Preserve the frozen suite.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Map critical paths by package, crate and stage using actual Cargo epochs, profiles and physical worker events. Compute coverage needed for 2× and distinguish simulated savings from measured ones. Reject a shifted clock and a missing selection.
- [x] #2 Separate launch, I/O and verified in-process execution for the generated models, adler2 and both lexer libraries. Recheck CPU-only args-cli clean dev and generic public edit with controlled scheduling. Keep raw paired distributions, checksum mutation results and unresolved effects in Hyp.
- [x] #3 From the traces select and preregister the highest critical-path dependency outside the selected pair in generic or derive-json, including package ID, features and exact input boundary. Record tie-breaking, profile, host stages and measurement scope before implementation.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Map pinned Cargo, rustc and worker clocks, reject invalid joins, model schedule bounds, time checked native workloads and paired CPU controls on GX10. Record Hyp results and preregister the measured remaining dependency in TASK-055.02.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Final GX10 just coverage-model exited 0 in runs/coverage-model-du6abcrx. Hyp H-3f98e00f, E-c1535fbc, E-19487ca8 include raw paired records, controls and profiles. Verified UTC joins on five pristine graphs and both physical submissions on the separate compiler GPU graph. Missing dispatch and shifted epoch rejected. 0.229% kernel duty fraction in the separately instrumented compiler graph. Fixed-schedule model 1.459x for deleting both libraries and itertools, 1.344x for deleting eligible backend events everywhere. Both are simulations. Registered itertools 0.14.0 in TASK-055.02 before implementation. Caught all four native checksum mutations. Native medians GPU/stock 3.517x models, 44.264x Adler, 18.725x XID, 39.614x lexer. All quality checks miss 1.05. Disabled/stock CPU-only medians 1.018x args-cli clean dev and 1.021x generic public edit. Open causes in G-34d017e8 and G-4033d3ea. Local targeted seven tests passed, local QA and architecture review cleared by coordinator.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Add reproducible five-graph critical path and native quality diagnostics. Lock the highest marginal dependency in TASK-055.02. Retain all measured regressions and independent controls in Hyp.
<!-- SECTION:FINAL_SUMMARY:END -->
