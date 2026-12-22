---
id: TASK-137
title: >-
  Intern original runtime bodies in the pinned Rust compiler without host MIR
  providers
status: To Do
assignee: []
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:02:00Z'
labels:
  - research
  - wave14
  - metadata
  - native
dependencies:
  - TASK-130
  - TASK-132
priority: high
ordinal: 140000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-intern and private rustc fork. Start with E-562dd346. Mechanically intern original typed locals and projections, calls, cleanup, substitutions, closure environments and allocation identities as pinned rustc MIR. Repair missing semantic decisions on the GPU. Keep original ownership. Do not consult pristine body outputs to compile or silently substitute host forwarders.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Check the full 35 original optimized owners and scalar in a private session against independent stock results for both entry policies. Exercise validation and an edit. Detect stale equal-shape parent, literal and cleanup changes. Keep query tripwires active.
- [ ] #2 Measure time to intern and release metadata on GX10. Preserve TASK-120 gates for publication and fresh stock generic consumers. Record any affected query, runtime, ordering or identity blocker explicitly.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Report mechanical in-memory interning wall time separately from metadata emission and release. An isolated interned session is not published stock metadata. TASK-120 now depends on this work.
<!-- SECTION:NOTES:END -->
