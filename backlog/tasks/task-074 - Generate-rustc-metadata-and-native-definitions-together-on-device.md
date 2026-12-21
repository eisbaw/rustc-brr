---
id: TASK-074
title: Generate rustc metadata and native definitions together on device
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T21:01:00Z'
labels:
  - wave5
  - research
  - metadata
  - parallel
dependencies:
  - TASK-073
priority: high
ordinal: 77000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/resident-metadata. Port original rmeta ordering, definition tables, type references, reachable allocations and MIR encoding alongside mono collection. Preserve early metadata eligibility with physical completion evidence. The pinned format remains experimental.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Publish to isolated targets only. Gate early release on upstream-equivalent error checks, account for subsequent native failure and rerun after repair. Trace which dependent compilations start before code generation completes and measure impact.
- [ ] #2 Have pristine rustc import the GPU-produced itertools metadata into a stock caller that specializes a generic. Compare the generic executable separately with a clean build. Include a metadata-only request and reject a stale reference.
<!-- AC:END -->
