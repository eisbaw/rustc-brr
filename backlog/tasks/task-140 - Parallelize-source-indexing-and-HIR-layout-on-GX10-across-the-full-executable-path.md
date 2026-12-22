---
id: TASK-140
title: >-
  Parallelize source indexing and HIR layout on GX10 across the full executable
  path
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T08:15:00Z'
updated_date: '2026-12-22T08:17:00Z'
labels:
  - research
  - wave14
  - performance
  - native
  - parallel
dependencies:
  - TASK-136
priority: high
ordinal: 143000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The eight-bin SRC6 trace shows expensive single-block source declaration scans and a single-thread HIR seal, plus large host probe costs. Use candidates/source-scan to distribute declaration compaction over many blocks and HIR offsets over lanes. Keep original CLI, single submission, matched CPU, outputs and the existing serial implementation as a direct control. No predefined application structure.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Measure the same direct 1023-function program and eight-bin release build, matched CPU, baseline and parallel scan. Compare physical transfer, device overlap, throughput, paired wall times and identical bytes. Keep cold startup explicit.
- [ ] #2 Exercise declaration order, constants, private and public visibility, errors and graph limits. Compare copies and plan time per stage. Include a mutation that crosses a scan tile.
<!-- AC:END -->
