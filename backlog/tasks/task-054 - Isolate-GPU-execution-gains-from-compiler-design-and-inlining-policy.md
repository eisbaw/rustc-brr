---
id: TASK-054
title: Isolate GPU execution gains from compiler design and inlining policy
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
updated_date: '2026-12-21T10:43:00Z'
labels:
  - wave4
  - whole-crate
  - control
  - cpu
dependencies:
  - TASK-052
  - TASK-053
priority: high
ordinal: 55000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implement candidates/source-flat-cpu as an independent control using the same indexed compiler rules, accepted source input, materialization, optimization policy and native output contract. E-71e4e698 found 2.159× versus stock on generated HIR Cargo but only 1.007× versus matched LLVM.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile the same source libraries and edited clients, with equal job budgets. Reconcile exported interfaces, semantics, code size and instruction differences. Detect a skipped pass or a changed inline policy.
- [ ] #2 Run balanced CPU, GPU, pristine and matched LLVM trials on GX10 with raw data in Hyp. Separate cold and persistent lifetimes. Withhold device-only attribution wherever equivalence fails.
- [ ] #3 Require the TASK-052 and TASK-053 interfaces with identical exported sets for both optimizer modes. Mark configurations lacking a flat CPU comparison as ineligible for GPU-specific attribution.
<!-- AC:END -->
