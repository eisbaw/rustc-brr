---
id: TASK-001
title: Freeze the GX10 benchmark corpus and profiling protocol
status: To Do
assignee: []
created_date: '2026-12-20T18:19:00Z'
labels:
  - baseline
  - gx10
dependencies: []
references:
  - PRD.md
priority: high
ordinal: 1000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Preregister inputs and boundaries for Hyp X-c37a35fe before changing rustc.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Pin a CLI, generic-heavy library, proc-macro workspace, compiler workload and small control with lockfiles, checksums and offline preparation.
- [ ] #2 Define clean release, dev, no-op and leaf/public edits. Freeze job counts, flags, cache state, timing and exclusions per PRD.
- [ ] #3 Verify identical observable results on two clean repetitions and separate setup from timing.
<!-- AC:END -->
