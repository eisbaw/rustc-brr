---
id: TASK-027
title: Overlap independent translation units through concurrent GPU streams
status: Done
assignee:
  - '@streams'
created_date: '2026-12-20T21:54:00Z'
updated_date: '2026-12-20T22:53:00Z'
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
- [x] #1 Prove concurrent in-flight requests and measure actual device overlap or lack of overlap using events or traces. Test out-of-order replies, malformed or disconnected peers, fallback isolation and exact output parity. Keep per-request errors explicit.
- [x] #2 Run balanced GX10 measurements for concurrent and dependency-gated graphs and ordinary Cargo, reporting queueing, throughput, wall time, startup and memory with controls. Record prediction, samples and decision in Hyp.
- [x] #3 Correlate device activity with request identity and verify that a forced-serialized negative control reports no device overlap.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Isolate concurrent CUDA streams behind the existing client. Verify replay identity and forced serial traces, then compare independent, dependency-gated and real Cargo builds.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Use pinned slot-local memory, nonblocking streams and completion events. Separate synchronized replay of real requests from natural Cargo arrivals. Concurrent host submissions do not establish device overlap.

Early TASK-023 instrumented real Rust jobs arrived 251 ms apart, so a warm server may have almost zero concurrent work naturally. Report real arrivals separately from synchronized tests. Prove overlap or absence using nsys CUPTI device activities and a forced serial control. Include a same symbol different bodies/out-of-order case and test disconnects with mixed good/bad neighbors.

Original GX10 streamd absent, then verified nonblocking streams with preallocated private buffers, independent readers, per-request IDs, replay barrier and forced-serialized negative. Oracle, coverage, cargo-gpu, differential, unit-streams and queue diagnostic all passed. A first cargo-gpu detected stale pins during harness edits and passed after re-pinning. Parallel review GO. QA Nix just e2e and test green (3 and 23). See H-bc35a064 and E-f0f8a8d3, E-ee3cc8ab for raw timings, traces, queueing, memory and graph scope.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
CUPTI measured 561.824 µs synchronized kernel overlap, 0 µs serialized, 26.624 µs natural wide and zero natural gated or classify. The wide graph median paired build ratio single/streams 0.992× missed the target. Keep the stream service optional.
<!-- SECTION:FINAL_SUMMARY:END -->
