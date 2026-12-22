---
id: TASK-160
title: Cut real Cargo discovery latency and isolate its CPU contribution
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T11:05:00Z'
updated_date: '2026-12-22T11:55:00Z'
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
- [x] #1 On GX10 compare ordinary stock, discovery-only stock, prior resolved CPU and GPU PIE and discovery-enabled CPU and GPU PIE. Measure first dispatch, full wall and program runtime for cold and persistent fresh builds, three randomized groups after warmup. Charge the initial misses to cold and keep 2x and 10x gaps visible.
- [x] #2 Require exact permitted probes, compiler, sysroot, target, flags and relevant environment. Reject stale entries and altered responses. All compilation and other calls must still run. Require four fresh artifacts, matched outputs and native receipts, including the final GPU link.
- [x] #3 Keep unwrapped timed stock plus a pass-through stock control to time actual probe execution and distinguish the 49–53 ms dispatch delay. Accept only successful diagnostic-free probes with empty stdin for the dash form. Check cold misses and warm hit bytes. Label the historical external Unicode pin as prepared and report its setup cost separately.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GX10 release E-128fb5ad has median 108.68 ms before the first Python dependency wrapper timestamp and 122.1 ms before native work. Separate discovery, process start, and preparation from GPU execution. Measure the historic prepared original PIE1 control in this task, preserving pin_ns and full 4-unit limitations.

GX10 prepared workspace pinned release --development, E-887169bd D-28923977 supports H-c376d10e for source-free discovery. External Unicode pin 443.962 ms outside these four-unit builds. Three randomized warm groups after warmup. Unwrapped stock 416.611 ms, pass-through probes 41.214 ms execution, stock-cache 378.017, resolved CPU 212.897 cached 172.834, GPU 202.272 cached 185.594. Warm GPU first dispatch 54.75 to 20.30 ms (paired 4.87% of stock), saving 16.678 ms. Cold GPU cached 528.066 vs stock 419.008. Warm GPU cached paired 2.192x over stock, 143.93 ms above 10x budget, program runtime 3.309x worse. Both native worker intervals together median 12.51 ms GPU vs 5.67 ms CPU. Initial misses, hits, probe bytes, real compiler dispatches and linked product, fault controls passed. Default clean-clone launcher fixed after QA caught missing LEXER_CACHE. Measured prepared workspace, independent clean replay remains TASK-165.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Discovery reuse cuts startup for the prepared four-unit experiment. Matched CPU remains faster. This does not meet the 10x goal or the runtime requirement.
<!-- SECTION:FINAL_SUMMARY:END -->
