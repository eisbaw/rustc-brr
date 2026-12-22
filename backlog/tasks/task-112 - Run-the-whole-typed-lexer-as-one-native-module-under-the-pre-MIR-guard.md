---
id: TASK-112
title: Run the whole typed lexer as one native module under the pre-MIR guard
status: To Do
assignee: []
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T03:43:00Z'
labels:
  - research
  - wave10
  - native
  - typed
  - journey
dependencies:
  - TASK-110
  - TASK-111
priority: high
ordinal: 115000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build candidates/lexer-module by combining the generated, escape and iterator graphs into one guarded native pipeline. Preserve original item identities across independent queues. Address TASK-068 semantics and the full library section of TESTING.md. Never add coverage across separate runs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 All 74 bodies in one input, matched 417 calls, lexical and solved loan facts, drop elaboration, unwind paths and native instance inventory. Validate object membership and linked execution through a multi-API client and reject a crossed identity, missing root and invalid loan.
- [ ] #2 Record the single-submit CUDA profile, bytes, host type cost and matched CPU wall. Keep stock ABI, metadata and delivery obligations in TASK-068 open until genuinely verified.
- [ ] #3 Catch a callback panic after partial progress with unwind enabled and match stock mutations, order and exact drops. Abort or trap fails.
<!-- AC:END -->
