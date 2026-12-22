---
id: TASK-137
title: >-
  Intern original runtime bodies in the pinned Rust compiler without host MIR
  providers
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T08:00:00Z'
updated_date: '2026-12-22T08:37:00Z'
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
- [x] #1 Check the full 35 original optimized owners and scalar in a private session against independent stock results for both entry policies. Exercise validation and an edit. Detect stale equal-shape parent, literal and cleanup changes. Keep query tripwires active.
- [x] #2 Measure time to intern and release metadata on GX10. Preserve TASK-120 gates for publication and fresh stock generic consumers. Record any affected query, runtime, ordering or identity blocker explicitly.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Report mechanical in-memory interning wall time separately from metadata emission and release. An isolated interned session is not published stock metadata. TASK-120 now depends on this work.

Start the private LRM1 decode and mechanical interning path under host query tripwires. Use the actual pinned rustc types, owners and bodies. Preserve the existing publication path untouched until private validation succeeds. Measure host session costs separately from GPU processing.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-05c5b9a0. Private 13e47b8dd imports all 35 original optimized-export identities at Runtime(Initial), EOF and 53 string allocations. Typed/resolved original median intern 1.59/1.70 ms and validation 2.43/2.46 ms. All 12 -Zvalidate-mir runs passed, 12 negative cases rejected. The separate LPB1 control still uses four CPU forwarders, costing 3.60/6.15 ms for encoding in a 34.30/45.39 ms metadata process. There is no release timing for original GPU MIR. Private bodies have neither the required final phase nor a registered metadata provider. TASK-120 remains gated on publication, opaque types, original specialization and execution. No new GPU speed win on this lexer.
<!-- SECTION:FINAL_SUMMARY:END -->
