---
id: TASK-134
title: Measure the 10x Cargo wall budget and locate the first cost that exceeds it
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T07:45:00Z'
updated_date: '2026-12-22T07:47:00Z'
labels:
  - research
  - wave13
  - performance
  - wall-clock
dependencies:
  - TASK-131
priority: high
ordinal: 137000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User raised the target to 10x end-to-end wall reduction via native GPU acceleration. Preserve the 2x milestone. Use candidates/compiler-budget and actual Cargo timestamps across the concurrent workload and frozen compiler package. Separate unavoidable costs on the observed schedule from hypothetical new schedules.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Recalculate paired cold and persistent ratios to pristine and indexed CPU. Charge startup and identify the observed time between Cargo, library, program submission and completed links without double counting simultaneous sessions.
- [x] #2 Report the 10x budget and residual even if service time vanishes. Identify what must change next. Retain all original workload, quality and coverage gates.
<!-- AC:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-57ab9acd supported by E-164b291a. just compiler-budget verifies both archived datasets and computes 18 wall partitions, paired speedups and union-of-request bounds. Frozen typed warm prefix 87.411 ms and final tail 50.463 ms each exceed the complete 36.280 ms target. Zero-service paired estimates barely reach 1.53x to 1.54x warm, still below 1 cold. Prioritize a wider native source boundary, archive generation and final executable construction. The experiment measures current schedules only.
<!-- SECTION:FINAL_SUMMARY:END -->
