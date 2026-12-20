---
id: TASK-007
title: Validate the integrated compiler and expand real crate coverage
status: Done
assignee:
  - '@coverage'
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:12:00Z'
labels:
  - correctness
  - resident-mir
dependencies:
  - TASK-005
  - TASK-006
references:
  - PRD.md
priority: high
ordinal: 7000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test the entire GPU path on GX10. Expand language and dependency support as whole programs expose gaps.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Pass the differential suite and appropriate upstream run-pass, codegen and UI cases. Compare incremental edits to clean rebuilds.
- [x] #2 Account for every unsupported crate, CPU service and failed input. Run the fixed corpus with native output checks and retain minimized regressions in the test suite.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Exercise GX10 with distinct GPU stress kernels and Cargo relinking on edits, CPU checks of pinned upstream inputs and explicit GPU diagnostics, per-crate coverage of the frozen suite, then bind worker sources and binary to the run.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-006. Compare with just oracle --worker /absolute/path/to/worker on GX10. Pilot passed 136 cases. Extend to >10 simultaneously live scalars for spills, fold and dead-code counters, bool and u64 generic specializations, and invalid or unsupported features. Fingerprint worker.cu, all candidate *.hpp files and built worker for comparative timings. Keep the 1.35x model and 0.33s cold pilot distinct.

Initial coverage failed on a path type and then on a generic binary name colliding with the frozen generic package directory. The full command now exercises both in one run with isolated frozen paths. CUDA source/binary identity verified, controlled edited lower.hpp rejected exit 1. No GPU miscompile observed. Real Cargo support gap tracked as TASK-013.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 just oracle --worker passed 136 cases and just coverage passed 204 more, both exit 0. Coverage tests executed 4 spill slots, 1 fold, 3 eliminations, bool and u64 instances. Pinned upstream run-pass and selected codegen assertion passed on CPU, GPU opt-in preserved UI diagnostics, adapted upstream functions passed through GPU. Edited hybrid CLI kernel and host dependency matched clean builds. The fork explicitly rejected all 32 frozen Cargo requests on the invocation contract before inspecting MIR. CPU native outputs all passed. E-5825dcb3 records exact results, limits and checksums. QA reports just e2e exit 0.
<!-- SECTION:FINAL_SUMMARY:END -->
