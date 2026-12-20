---
id: TASK-008
title: Profile the complete port and iterate on the GX10 critical path
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
updated_date: '2026-12-20T19:11:00Z'
labels:
  - profile
  - resident-mir
  - gx10
dependencies:
  - TASK-007
references:
  - PRD.md
priority: high
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Test Hyp X-e243d0f9. Measure the unrefined port first. Correlate host traces and GPU timelines, including queueing, startup, memory traffic, divergence, spills, tail functions, object assembly and link.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Report paired end-to-end results, generated code quality, resource use and coverage versus control. Separate cold and warm runs.
- [ ] #2 Record the largest measured bottleneck, make a targeted change, rerun paired trials and correctness checks. Keep null results and unexplained data in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-007. E-5825dcb3 records 32/32 ordinary Cargo output rejections and the validated mixed Cargo CLI. Profile the supported scalar kernels only with fully disclosed CPU work and startup. No whole-suite speedup exists yet. After syncing use local just pin-inputs and GX10 just worker then control.preflight() and control.verified_worker(). New CUDA source digest covers worker.cu and *.hpp, including the header-only lowerer shared with CPU.
<!-- SECTION:NOTES:END -->
