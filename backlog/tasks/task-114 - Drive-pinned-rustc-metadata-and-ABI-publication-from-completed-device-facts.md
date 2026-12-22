---
id: TASK-114
title: Drive pinned rustc metadata and ABI publication from completed device facts
status: To Do
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T03:43:00Z'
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
- [ ] #1 Demonstrate a stock import of the device-produced API. Verify the origin of its opaque return, closure type, calling convention and external dependency. Measure provider closure, serialization and publication separately. Trap a forced host reanalysis and a stale row or allocation.
- [ ] #2 Distinguish metadata-only and combined artifacts with the pinned sysroot. Record missing full-library rows, exported MIR, generic instances and allocation obligations and costs for the whole module. This host encoder does not satisfy TASK-074.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Define the shared publication contract in TESTING.md before implementing the iterator. Pin compiler, dependency and sysroot identities. Reject stale body-only replacements.
<!-- SECTION:NOTES:END -->
