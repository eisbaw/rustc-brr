---
id: TASK-160
title: Cut real Cargo discovery latency and isolate its CPU contribution
status: To Do
assignee: []
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:06:00Z'
labels:
  - research
  - wave18
  - cargo
  - controls
dependencies:
  - TASK-158
priority: high
ordinal: 163000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/program-discovery. Trace discovery through both first dependency dispatches in the unmodified four-unit graph. Reuse only source-free toolchain facts inside the worker lifetime. Adapt target-discovery to real Rust invocations and carry this through the fused final link. No target reuse or package outputs in the discovery cache.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 On GX10 compare ordinary stock, discovery-only stock, prior resolved CPU and GPU PIE and discovery-enabled CPU and GPU PIE. Measure first dispatch, full wall and program runtime for cold and persistent fresh builds, three randomized groups after warmup. Charge the initial misses to cold and keep 2x and 10x gaps visible.
- [ ] #2 Require exact permitted probes, compiler, sysroot, target, flags and relevant environment. Reject stale entries and altered responses. All compilation and other calls must still run. Require four fresh artifacts, matched outputs and native receipts, including the final GPU link.
- [ ] #3 Keep unwrapped timed stock plus a pass-through stock control to time actual probe execution and distinguish the 49–53 ms dispatch delay. Accept only successful diagnostic-free probes with empty stdin for the dash form. Check cold misses and warm hit bytes. Label the historical external Unicode pin as prepared and report its setup cost separately.
<!-- AC:END -->
