---
id: TASK-014
title: Sweep independent exports beyond the 16-definition compiler limit
status: To Do
assignee: []
created_date: '2026-12-20T19:20:00Z'
labels:
  - research
  - scaling
dependencies:
  - TASK-009
priority: medium
ordinal: 14000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Hyp P-1fe8903a needs 1,16,256,4096 independent exports with identical scalar body and generic helper. TASK-009 was limited to a three-definition pilot and one 16-definition tree, one export each. Scale the compiler capacity and symbol handling before interpreting an export-count sweep.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Support bounded variable-size MIR and ELF with sufficient export capacity; validate actual symbols, native results and byte parity.
- [ ] #2 Compare pack-through-object against the best CPU option for every point including cold/warm startup, and record the measurement or failure per point in Hyp.
<!-- AC:END -->
