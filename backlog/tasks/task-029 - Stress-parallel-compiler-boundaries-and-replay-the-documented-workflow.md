---
id: TASK-029
title: Stress parallel compiler boundaries and replay the documented workflow
status: To Do
assignee: []
created_date: '2026-12-20T21:54:00Z'
updated_date: '2026-12-20T22:53:00Z'
labels:
  - wave2
  - hardening
  - verification
dependencies:
  - TASK-028
priority: high
ordinal: 29000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Consolidate hardening of the wave after the parallel designs stabilize. Review switch combinations and data ownership. Reproduce the normal GX10 developer path with the final fork and candidate commands.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Pass adversarial sizes, deterministic repeated schedules, malformed and stale inputs, seeded differential builds and intentional mutation checks. Run Compute Sanitizer on the new CUDA paths. Fix confirmed defects and retain reproducers.
- [ ] #2 Validate documented examples, the clean fork restoration and identity gates, run local and remote regression checks and sync the final sources. Report verified scope and residual limitations in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If hardening changes compiler behavior, repeat affected confirmation trials and supersede stale results.

TASK-027 reviewers identified a possible late-flush race. Ensure unit-streams/queue_probe.py and measurement harness read service logs after shutdown or definite flush for the last response, so a delayed post-send write cannot cause a false incomplete-burst failure. Add regression coverage if confirmed. Preserve trace correlation and single-request-only IR fact snapshots.
<!-- SECTION:NOTES:END -->
