---
id: TASK-161
title: Compile both independent dependency libraries from original source on CUDA
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:19:00Z'
labels:
  - research
  - wave18
  - native
  - dependencies
dependencies:
  - TASK-158
priority: high
ordinal: 164000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-libraries. Extend the existing SRC4 Unicode compiler and native constant evaluation to accept the original unicode-xid and bench-input Cargo invocations. Generate real definitions, tables and public constant values from fresh source on device. Import via the pinned rustc format. Keep any host metadata encoding explicit. Remove reliance on prior dependency builds or precomputed application identities.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prove fresh dependencies load from a pristine Rust client and the original lexer. Check symbol ownership, table edge inputs, BIAS as const, metadata-only requests and absence of stock compilation for both selected units. Reject unsupported source with no output. Keep shared API and template limitations explicit.
- [x] #2 Compare indexed CPU and GPU on GX10. Record actual inputs, host work, transfers, startup, concurrent eligibility and kernel times. Exercise separate same-path edits of the constant and a Unicode predicate in an isolated path graph. Compare behavior with stock after each edit.
- [x] #3 Replace delivery.pin and the hardcoded XID tuple in the new path. Bind the current metadata hash and SVH to projection. Show the real stock const evaluation of BIAS even if no object exists. Quantify changed inlining for materialized predicates.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Replace serial socket admission for the two ready units. Record both native workers and ensure neither request gets a forward-to-host reply.

Exercise the existing native SRC4 and SRC5 compilers together, keeping actual stock imports as a control. Replace the LPB1 dependency identity and symbol assumptions with a current-target import contract.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-b31de802 supports H-ad198c02. Full frozen stock downstream build and two local dependency edits on GX10. Both native source requests, CTFE, metadata, marker and rejection checks pass. Both projections use freshly selected metadata and reject stale identities and swapped symbols. Separate slots but no kernel overlap. Paired GPU 0.629x stock cold, 1.020x persistent and 1.008x matched CPU persistent. E-97d9ebb4 shows mixed prior results. Native lexer and consumer integration remain TASK-162.
<!-- SECTION:FINAL_SUMMARY:END -->
