---
id: TASK-136
title: Drive a wide Cargo release build from source through parallel final links
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:17:00Z'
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
- [x] #1 Check clean builds, fresh no-op, one leaf, invalid edit, repair and several external inputs in pristine and native binaries. Confirm every intended function is reachable and there is no fallback, stale result or precompiled application code.
- [x] #2 Measure empty targets from Cargo launch to finished links including cold startup. Screen at eight jobs and separate persistent service versus pristine, disabled, serialized GPU and matched flat CPU. Show per-program runtime and size, phase breakdown, transfer counts, actual overlap and paired 2x and 10x outcomes. Bound attribution when linker or runtime policy changes.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Freeze seeds, graph and bin count, all helper counts and settings before timing. Confirm 256 KiB, 2048 item and 65536 node limits first. Check intended leaves for reachability and actual execution. Separate Cargo probes from selected actions. Validate exact target, profile, emit and output filename. Require dep-info freshness on changed source, driver and worker. Reject unsupported flags and suppress success on failed or stale publication. Charge the same job budget.

Freeze GPU and CPU worker counts and concurrency policy. Pair parallel native CPU and GPU under the same eight-job budget. Report persistent and startup-inclusive ratios independently.

Frozen before timing. One dependency-free package, 8 independent binaries model0..model7, seeds 520023..520030, 512 unique loops and 511 internal calls per bin plus main. 22,010 HIR nodes in first pilot. Release CGU1, 8 jobs, 8 cores and 8 worker slots, SSA 30. One startup-inclusive clean target per mode, three persistent shuffled clean pairs. Compare serial CUDA, parallel CUDA, parallel indexed native CPU, stage1 control and disabled fork. Profile separately.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-a4034940. Eight compiled simultaneously with 52.66% multi-request kernel time and peak eight, serial control one. Clean warm paired 25.27x stock, 1.02x parallel CPU and 1.13x serial GPU. Isolated cold startup plus first real Cargo 3.13x stock, 0.159x CPU. Comparison includes a different compiler and a minimal syscall runtime, custom direct ELF layout and no library dependencies. E-056af6e6 retains unisolated pilot. Five runtime inputs, bitmap probes across 4096 loop leaves, hashes including fresh artifacts, invalid repair, driver and worker invalidation. TASK-140 targets remaining GPU serial work.
<!-- SECTION:FINAL_SUMMARY:END -->
