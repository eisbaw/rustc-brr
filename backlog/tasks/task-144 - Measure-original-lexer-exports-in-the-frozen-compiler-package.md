---
id: TASK-144
title: Measure original lexer exports in the frozen compiler package
status: To Do
assignee: []
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T08:41:00Z'
labels:
  - research
  - wave15
  - journey
  - performance
  - cargo
dependencies:
  - TASK-120
  - TASK-142
priority: high
ordinal: 147000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-original-cargo. Build a clean release of the original compiler package under real Cargo using the device's original MIR metadata. Keep clients unchanged. Resolve remaining gates in TASK-115 and both earlier analysis entries.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exercise no-op, leaf, dependency edit, fresh import and failure recovery. Check input identity, all native requests, panic and drop behavior in stock consumers. Show all host-built crates and any host codegen.
- [ ] #2 Compare CPU, GPU and stock under matched budgets, including cold service and hot trials. Measure the 2x and 10x thresholds, equivalent work, executable runtime, size and peak memory. Keep the five-package claim gated.
- [ ] #3 Replay both policies in a clean GX10 checkout restored from verified bundle and pinned stage1 with one Nix Just command. Require pristine, disabled and matched CPU comparisons, zero no-op requests, consumer edit and API break/repair matching clean edited products. Apply TESTING.md screen and PRD confirmation independently.
<!-- AC:END -->
