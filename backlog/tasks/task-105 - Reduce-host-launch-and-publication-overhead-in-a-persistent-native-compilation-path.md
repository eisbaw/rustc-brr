---
id: TASK-105
title: >-
  Reduce host launch and publication overhead in a persistent native compilation
  path
status: To Do
assignee: []
created_date: '2026-12-22T02:45:00Z'
labels:
  - research
  - wave9
  - performance
  - rustc
dependencies:
  - TASK-102
priority: high
ordinal: 108000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/iterator-driver move repeated process setup and file handoffs out of the selected Cargo hot path. Use the fork and native CUDA context across requests with fresh sessions and no reused compiler answers. Charge all host work including any remaining adapter, encoding and linking.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Show fresh work on original, edited, failed and repaired builds and correct freshness. Validate host provider boundaries and reject crossed responses. Separate one-time initialization from the full first build.
- [ ] #2 Measure against TASK-102 and matched CPU including release latency distributions, trace-based attribution and executable runtime. Report failures and remaining host work.
<!-- AC:END -->
