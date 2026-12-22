---
id: TASK-097
title: Infer the nine-body escape graph from resolved Rust declarations on CUDA
status: To Do
assignee: []
created_date: '2026-12-22T01:50:00Z'
labels:
  - research
  - wave8
  - native
  - analysis
  - frontend
dependencies:
  - TASK-092
priority: high
ordinal: 100000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In candidates/lexer-infer start from the whole untyped resolved declaration input. Port the original method, obligation, substitution, adjustment and capture decisions for unescape_char and its dependencies. Use this earlier boundary to drive the native backend in one submission. Add declaration inputs if necessary, never host-inferred local answers.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Apply the earlier-input and execution protocols in TESTING.md. Check all nine bodies against independent THIR and the typed compiler including method targets and substitutions. Reject invalid loan, method decoy and mismatched type at the worker. Tripwire host typeck and MIR and forbid prefilled answers.
- [ ] #2 Compare on GX10 from compiler launch through resident publication with CPU-equivalent and typed controls. Measure the complete lexer attempt. Keep TASK-067 open until its library criteria pass.
<!-- AC:END -->
