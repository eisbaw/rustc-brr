---
id: TASK-136
title: Drive a wide Cargo release build from source through parallel final links
status: To Do
assignee: []
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:02:00Z'
labels:
  - research
  - wave14
  - journey
  - performance
  - concurrency
dependencies:
  - TASK-135
priority: high
ordinal: 139000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/executable-cargo. Exercise a separate Cargo package with independent binaries from TASK-135. Use real Cargo launches, stock source syntax and an opt-in compiler driver, including dep-info and exact target binding. Generate an input-dependent workload with breadth comparable to the prior 8192 function screen. Do not select inputs after measuring. Do not weaken the frozen suite.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Check clean builds, fresh no-op, one leaf, invalid edit, repair and several external inputs in pristine and native binaries. Confirm every intended function is reachable and there is no fallback, stale result or precompiled application code.
- [ ] #2 Measure empty targets from Cargo launch to finished links including cold startup. Screen at eight jobs and separate persistent service versus pristine, disabled, serialized GPU and matched flat CPU. Show per-program runtime and size, phase breakdown, transfer counts, actual overlap and paired 2x and 10x outcomes. Bound attribution when linker or runtime policy changes.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Freeze seeds, graph and bin count, all helper counts and settings before timing. Confirm 256 KiB, 2048 item and 65536 node limits first. Check intended leaves for reachability and actual execution. Separate Cargo probes from selected actions. Validate exact target, profile, emit and output filename. Require dep-info freshness on changed source, driver and worker. Reject unsupported flags and suppress success on failed or stale publication. Charge the same job budget.

Freeze GPU and CPU worker counts and concurrency policy. Pair parallel native CPU and GPU under the same eight-job budget. Report persistent and startup-inclusive ratios independently.
<!-- SECTION:NOTES:END -->
