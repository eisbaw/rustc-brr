---
id: TASK-153
title: Track MIR cleanup mode in Cargo freshness
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T10:02:00Z'
updated_date: '2026-12-22T10:49:00Z'
labels:
  - research
  - wave16
  - hardening
  - metadata
dependencies:
  - TASK-148
priority: high
ordinal: 156000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
RUSTC_GPU_INLINE_MIR selects a different accepted LRM1 opcode set. It is currently used only by the standalone publication screen. Before Cargo adoption, bind it to the same tracked environment and driver identity as export and intern modes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Changing mode under a shared Cargo target invalidates the correct work. Unchanged mode remains fresh. Old and new worker packets are never silently crossed.
- [ ] #2 Track the cleanup selection in Cargo-visible inputs, driver, worker and persistent publisher identity. Switch off to on to off under one target with no-op checks. Reject mismatches including an incompatible live publisher.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
After standalone cleanup and final link trials, isolate cleanup mode as a single changing Cargo-visible input. Use same worker paths and compiler for off, on, off. Require crossed packets and stale publisher requests to fail before publication.
<!-- SECTION:NOTES:END -->
