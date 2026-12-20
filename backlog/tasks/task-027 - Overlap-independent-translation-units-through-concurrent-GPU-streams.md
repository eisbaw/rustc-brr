---
id: TASK-027
title: Overlap independent translation units through concurrent GPU streams
status: To Do
assignee: []
created_date: '2026-12-20T21:54:00Z'
updated_date: '2026-12-20T22:14:00Z'
labels:
  - wave2
  - gpu
  - inter-unit
dependencies:
  - TASK-023
priority: high
ordinal: 27000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/unit-streams. Implement a persistent compiler serving multiple independent rustc requests concurrently with CUDA streams and bounded buffer ownership. Compare to immediate serialized and existing batch service. Exercise real Cargo dependency scheduling.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prove concurrent in-flight requests and measure actual device overlap or lack of overlap using events or traces. Test out-of-order replies, malformed or disconnected peers, fallback isolation and exact output parity. Keep per-request errors explicit.
- [ ] #2 Run balanced GX10 measurements for concurrent and dependency-gated graphs and ordinary Cargo, reporting queueing, throughput, wall time, startup and memory with controls. Record prediction, samples and decision in Hyp.
- [ ] #3 Correlate device activity with request identity and verify that a forced-serialized negative control reports no device overlap.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use pinned slot-local memory, nonblocking streams and completion events. Separate synchronized replay of real requests from natural Cargo arrivals. Concurrent host submissions do not establish device overlap.

Early TASK-023 instrumented real Rust jobs arrived 251 ms apart, so a warm server may have almost zero concurrent work naturally. Report real arrivals separately from synchronized tests. Prove overlap or absence using nsys CUPTI device activities and a forced serial control. Include a same symbol different bodies/out-of-order case and test disconnects with mixed good/bad neighbors.
<!-- SECTION:NOTES:END -->
