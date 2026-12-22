---
id: TASK-145
title: Audit original metadata consumers and cold compiler services
status: To Do
assignee: []
created_date: '2026-12-22T08:40:00Z'
updated_date: '2026-12-22T08:41:00Z'
labels:
  - research
  - wave15
  - audit
  - hardening
dependencies:
  - TASK-143
priority: high
ordinal: 148000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Reconcile the selected delivery paths with original compiler behavior. Review service startup, toolchain freshness, public ABI, generated code, body export policy, private imported identities, diagnostics and measured wall latency. Independent QA and architecture review.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Audit stock import and reachability in both policies. Exercise one false-positive performance or correctness control per risk and recheck all Hyp data and Backlog references.
- [ ] #2 Evaluate remaining CPU-dominated fractions and fixed budget. Keep unsupported language, metadata and runtime claims explicit.
- [ ] #3 Review after the original publication attempt. If admitted require TASK-144 and independently reconcile the 34 missing downstream mono rows with original instance keys. Otherwise audit the failed gate and last working control, leaving TASK-120 and TASK-144 open. Retain failures and distinguish screening from confirmation.
<!-- AC:END -->
