---
id: TASK-126
title: Exercise the widest verified native compiler graph through Cargo edits
status: To Do
assignee: []
created_date: '2026-12-22T06:26:00Z'
updated_date: '2026-12-22T06:28:00Z'
labels:
  - research
  - wave12
  - journey
  - cargo
dependencies:
  - TASK-124
  - TASK-125
priority: high
ordinal: 129000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/compiler-replay. Revisit TASK-119, TASK-120, TASK-115 and the original TASK-067 to TASK-069 gates. Only admit validated native MIR for original metadata. Compare the strongest new executable integration with the existing isolated control. If a candidate fails after actual attempts, use Backlog to depend only on completed foundations and name the omitted region explicitly. No credit for replaying an unchanged baseline alone.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Repeat the clean GX10 journey on the frozen compiler graph with pristine, disabled and indexed CPU controls. Exercise a real consumer edit, library edit, dependency invalidation, no-op, negative and recovery. Confirm actual worker requests, native execution, output identity and stale rejection.
- [ ] #2 Report end-to-end times, generated runtime and size, startup, resource limits and which coverage checks are still unmet. Keep TASK-073 admission closed until original requirements hold.
- [ ] #3 A consumer-only edit rebuilds only the binary. Verify a fresh edited reference independently for each library and consumer edit. No-op must make zero worker requests. Treat three pairs as exploratory and keep PRD confirmation thresholds. Credit only newly exercised integrations.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Retain startup accounting, target isolation and link input hashes. Change an exported API without changing .text, verify actual dependency invalidation against clean references. Without TASK-120 allow explicitly partial trials only.
<!-- SECTION:NOTES:END -->
