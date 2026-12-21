---
id: TASK-072
title: Start GPU initialization alongside independent CPU compilation
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T23:07:00Z'
labels:
  - wave5
  - research
  - native
  - startup
dependencies:
  - TASK-058
  - TASK-063
priority: high
ordinal: 75000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/early-context. E-4c22c8d9 observed roughly 195 ms warmup and 103 ms shutdown. Compare an early one-shot context, a persistent context and deferred first use. Do not retain application outputs. Use the existing Service(warm=False) as the early-start control. Measure delayed creation on first selected unit and account for teardown explicitly.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Time from the same user command through successful executable completion and full cold worker teardown. Verify the same program and physical work across policies and detect a stale worker identity.
- [ ] #2 Report both time until the executable is usable and time through worker shutdown. Charge any advance startup and publish the break-even reuse count for persistent operation.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-20a575f1. Compare early, truly deferred on first request and persistent operation on generic. E-7869b21c first GPU request arrived 403–525 ms into generic, 56–59 ms into compiler, versus GPU startup 198 ms and teardown 105 ms. Hypothesis expects early initialization to hide at least half the measured startup on generic.

Additional pretest E-61bdd16b. In 10 cold one-shot runs per graph after warmup, median first send and first request delay until execution in ms were generic 761.6 and 0.23, compiler 58.2 and 139.5, args-cli 56.6 and 139.6, tiny 60.6 and 131.9. Shutdown medians 102.9–106.0 ms across all four. Prefer generic and compiler to distinguish early and late first use.
<!-- SECTION:NOTES:END -->
