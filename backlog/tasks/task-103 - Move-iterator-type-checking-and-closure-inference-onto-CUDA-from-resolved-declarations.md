---
id: TASK-103
title: >-
  Move iterator type checking and closure inference onto CUDA from resolved
  declarations
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T02:45:00Z'
updated_date: '2026-12-22T03:23:00Z'
labels:
  - research
  - wave9
  - native
  - inference
dependencies:
  - TASK-101
priority: high
ordinal: 106000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-infer extend the earlier QIN4 candidate to the real iterator including its full token graph, matching the typed controls without local answers. Keep independent owner work parallel. Maintain the query guard and compare against pinned upstream behavior.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Require original and edited graph execution, type and method facts, closure capture and loan checks against typed and pristine controls. Reject injected host inference and an invalid source at the right location. Reject unsupported full library attempts explicitly.
- [x] #2 Time a single resident submission through usable code on GX10 and the same CPU implementation. Include preparation, startup, bytes and any regression. Record the first unsupported family for TASK-067.
- [x] #3 First inventory and supply the FromFn, FnMut, opaque bounds and Index<RangeFrom<usize>> declaration facts. Independently validate the move and mutable closure state. Reject a missing impl or changed bound without importing local answers.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-675bbc97. Inventory core declarations and the opaque closure contract on an empty external reader. Extend the native QIN4 worker to infer 29 definitions without local answers. Check device facts against independent QIN5 and execution against pristine, force provider and obligation failures, and compare CPU and CUDA wall time.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-675bbc97 supported by E-3be23011. just iterator-infer. Preflight empty reader checks 19 functions, bounds and impls, adds seven indices and a version tag to the resolved upload. Rejected missing SliceIndex inventory globally, changed lifetime, removed move, conflicting loan E0499 at stock span, omitted local call, forbidden providers, prefilled QIN5 and full library. Owner 129 generated unescape::{impl#1}::fmt requires trait signatures and formatting. Solver specialized to this graph and core. TASK-067 remains open.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Native QIN4 through 29 callable definitions and a constant matched 192 stock calls, 5461 inferred vs typed instructions and the 5467-instruction edit. 65 and 60 tokens. No local host inference in profile. 14 kernels, 800452 in and 131608 back. Warm CUDA/CPU 3132/536 us, fresh projection and launch 336/35 ms. External reader construction and run separately 251 and 25 ms. No generated metadata.
<!-- SECTION:FINAL_SUMMARY:END -->
