---
id: TASK-122
title: Audit native loan, generic and batch results before expanding
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T05:22:00Z'
updated_date: '2026-12-22T06:17:00Z'
labels:
  - research
  - wave11
  - hardening
  - audit
dependencies:
  - TASK-118
  - TASK-121
priority: high
ordinal: 125000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Audit the last exercised whole-module paths. If a substantial blocker remains after actual attempts, use the CLI to depend only on completed foundations under audit and leave incomplete tasks open.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify independent negative controls, sanitizer replay, stale and mixed replies, mismatched dependency and timing boundaries. Repair reproduced defects. Record open limits and independent reviews.
- [ ] #2 Check Hyp evidence hashes, documentation and Backlog references including the original coverage gates.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Audit the direct compiler, LIX1, grouped valid and invalid requests, and E-752b458f clean release timings. Keep timestamps and semantic controls independent of sanitizer latency.
<!-- SECTION:NOTES:END -->
