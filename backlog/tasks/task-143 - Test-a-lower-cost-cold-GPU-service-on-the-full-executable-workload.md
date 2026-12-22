---
id: TASK-143
title: Test a lower-cost cold GPU service on the full executable workload
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T08:50:00Z'
labels:
  - research
  - wave15
  - performance
  - native
  - concurrency
dependencies:
  - TASK-138
  - TASK-140
  - TASK-141
priority: high
ordinal: 146000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/cold-executable. E-9fab244c found that startup dominates the first empty target. Allow Cargo to make progress while CUDA starts. Test fewer simultaneously allocated arenas than Cargo jobs and a compact layout keyed to actual source size. No source-specific answers or warmed contexts. Compare with identical overlap and probe policies on CPU. Identify CUDA context cost separately and quantify the remaining budget for a 10x win over stock and over the matched CPU control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Keep fixed eight-job input, native CPU and original GPU controls. Preselect candidate settings. Measure service launch through finished cold Cargo links, including queued time, memory and shutdown separately. Compare the same eight programs and monitor regressions on warm builds.
- [x] #2 Check concurrent requests, poisoned slot reuse, overflow and real cleanup. Measure actual CUDA overlap and report gain versus matched CPU separately. Aim below 140 ms cold on the generated graph. No frozen suite claim.
- [x] #3 Use the TESTING.md cold service clock and fresh discovery for each cold pair. Retain the previous eight-slot, matched-slot CPU, eight-job CPU and serialized GPU controls. Separate logical reservations from memory observations, queue costs and kernel overlap. Use preselected paired cold and persistent screens.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
User selected startup and throughput first, then original metadata. Test fresh service process per cold build. Primary managed four-slot overlap vs legacy eight-slot previous wait, both with fresh source-free discovery. Include parallel CPU eight and four, serialized GPU, original GPU overlapping and optional pageable controls. Three paired screens after warmup and independent traces. Report all attempts and separate reservations, touched memory observations, queues, final outputs and teardown.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-43a7298e, E-fdae6387, E-0b343f56. Three isolated pairs after preparation. Four packed CUDA slots reserve 768 MiB total, versus 2560 MiB for four ordinary slots. Packed 266.04 ms vs ordinary 339.52 cold, paired 1.282x. First CUDA call 195.2 ms, allocation 34.6, shutdown separately 117.6. Packed persistent 25.97 ms, paired 1.116x CPU4 vs 0.234x cold. Stock ratios 55.30x/5.38x are from a different compiler and runtime. Peak four concurrent requests vs one serialized. Managed prediction weakened, pilot warm numbers confounded by co-resident services. Overflow and poisoned slot reuse passed. Cold 140 ms missed. No suite claim. Memory snapshots cover the whole shared device through drain, before teardown. For CPU reservation use host in stats.json, label corrected after measurement.
<!-- SECTION:FINAL_SUMMARY:END -->
