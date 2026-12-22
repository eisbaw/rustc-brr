---
id: TASK-190
title: Harden GPU attribution and publication checks against crossed compiler results
status: To Do
assignee: []
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T16:10:00Z'
labels:
  - research
  - wave21
  - review
  - hardening
dependencies:
  - TASK-189
priority: high
ordinal: 193000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Review all wave outcomes including first failures. Carry the independent checks from TASK-182 into the retained audit. Keep full compiler coverage, cold starts, allocator ownership, arena and publication risks visible.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Bind final program nonce, request, child PID and object to program.err. Validate QIN4 trailer for projected arms only. Verify raw input bytes separately and bind graph identity on both. Check actual interrupt and retry logs. Reject crossed replies with identical output, stale memory reuse and same-count worker or command substitutions. Check raw runtime samples including eight-target builds. Reject a stale mapped driver with matching worker path and output.
- [ ] #2 Obtain parallel QA and architecture reviews. Verify activity attribution, CPU controls, provider ownership and pressure using retained inputs. Recompute wall ratios and request unions independently. Record precise open risks and file follow-ups.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-185 E-e92ef450 follow-up. Enforce position agreement for all expected diagnostics including E0369, verify roots and binding identities on raw graph variants, retain packed buffer bounds and reject truncated inputs before any public ABI. Verify unsupported methods cannot be published as a completed crate.
<!-- SECTION:NOTES:END -->
