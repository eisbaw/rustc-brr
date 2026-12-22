---
id: TASK-094
title: Parallelize graph traversal and fragment layout inside the typed CUDA compiler
status: To Do
assignee: []
created_date: '2026-12-22T01:50:00Z'
labels:
  - research
  - wave8
  - performance
  - native
dependencies:
  - TASK-092
priority: high
ordinal: 97000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-parallel replace the sequential walks over PCs and requests and serial per-body layout in lexer-native. Preserve the baseline. Use the full first execution proof in TESTING.md. Measure any remaining sequential bottleneck including ownership and instruction selection. A negative timing is a valid result.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare trusted inputs and mutations on CPU and CUDA. Match complete native outputs and guards for both source versions. Check edge and reachable instruction equivalence if scheduling changes layout.
- [ ] #2 Measure warmed and cold GX10 repetitions in randomized order against both baselines. Show kernel distribution, upload and publication and justify what became parallel. Report setup and host costs.
<!-- AC:END -->
