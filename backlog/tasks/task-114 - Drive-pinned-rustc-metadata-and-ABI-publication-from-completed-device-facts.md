---
id: TASK-114
title: Drive pinned rustc metadata and ABI publication from completed device facts
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T04:00:00Z'
labels:
  - research
  - wave10
  - metadata
  - rustc
dependencies:
  - TASK-108
priority: high
ordinal: 117000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Develop candidates/lexer-publication and the private pinned fork. Inventory the actual rmeta encoder dependencies for the complete lexer before optimizing. Provide a host mechanical encoder path and direct Rust ABI mapping from returned records, starting with the existing iterator. No adapter source recompilation, body templates, prior metadata bytes or stock local answer lookup in the measured path.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Demonstrate a stock import of the device-produced API. Verify the origin of its opaque return, closure type, calling convention and external dependency. Measure provider closure, serialization and publication separately. Trap a forced host reanalysis and a stale row or allocation.
- [x] #2 Distinguish metadata-only and combined artifacts with the pinned sysroot. Record missing full-library rows, exported MIR, generic instances and allocation obligations and costs for the whole module. This host encoder does not satisfy TASK-074.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Instrument the actual pinned encoder, then carry device-selected iterator API and native Rust ABI entries from the fused region into a guarded compiler publication. Check importability and corruption controls on GX10. Account for all remaining rows and CPU costs.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Define the shared publication contract in TESTING.md before implementing the iterator. Pin compiler, dependency and sysroot identities. Reject stale body-only replacements.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-54505087 GX10 just lexer-publication. Paired pinned import from both emissions. Direct AArch64 Rust entries and XID imports, no compiled adapter. Stock output 65 then 60, entry traps, E0597 and ten negative controls. Original combined publisher process 24.24 ms, generation 1.314 ms. Separate host declaration work including shape reconstruction remains. Full 5503 rows versus 1715 slice, 35 optimized MIR, 1 trivial const and 53 allocations still needed. TASK-115 owns full closure. 2.954 ms warm CUDA vs 0.803 ms CPU, no Cargo claim.
<!-- SECTION:FINAL_SUMMARY:END -->
