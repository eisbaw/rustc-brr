---
id: TASK-143
title: Test a lower-cost cold GPU service on the full executable workload
status: To Do
assignee: []
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T08:41:00Z'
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
- [ ] #1 Keep fixed eight-job input, native CPU and original GPU controls. Preselect candidate settings. Measure service launch through finished cold Cargo links, including queued time, memory and shutdown separately. Compare the same eight programs and monitor regressions on warm builds.
- [ ] #2 Check concurrent requests, poisoned slot reuse, overflow and real cleanup. Measure actual CUDA overlap and report gain versus matched CPU separately. Aim below 140 ms cold on the generated graph. No frozen suite claim.
- [ ] #3 Use the TESTING.md cold service clock and fresh discovery for each cold pair. Retain the previous eight-slot, matched-slot CPU, eight-job CPU and serialized GPU controls. Separate logical reservations from memory observations, queue costs and kernel overlap. Use preselected paired cold and persistent screens.
<!-- AC:END -->
