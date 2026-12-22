---
id: TASK-096
title: Cut host preparation for the real lexer without losing device inputs
status: To Do
assignee: []
created_date: '2026-12-22T01:50:00Z'
labels:
  - research
  - wave8
  - performance
  - rustc
dependencies:
  - TASK-092
priority: high
ordinal: 99000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-packing profile the CPU portion of QIN5 and QIN4. Prototype a fast path that removes actual measured work and feeds native execution directly. Choose options from provider and projection timings. Keep Nix for tools and the existing incremental bootstrap for development.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare selected inputs and execution after the change with the unchanged typed graph on the same sources. Require fresh identity and forbidden-provider controls, check both source variants and a dependency mutation. Do not silently drop facts.
- [ ] #2 Measure process, packing, transfer and total region latency on GX10 with paired release compilers. Account for residual CPU stages and the earlier whole-graph budget. Keep a negative if the candidate is slower.
<!-- AC:END -->
