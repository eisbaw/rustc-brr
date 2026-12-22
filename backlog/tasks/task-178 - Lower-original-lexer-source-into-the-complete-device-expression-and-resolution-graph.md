---
id: TASK-178
title: >-
  Lower original lexer source into the complete device expression and resolution
  graph
status: To Do
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:03:00Z'
labels:
  - research
  - wave20
  - native
  - source
  - hir
dependencies:
  - TASK-175
priority: high
ordinal: 181000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-front. TASK-171 inventoried 74 owners and typed zero. Replace host QIN4 construction with a device parser, expansion, binding and path resolution from the actual source bytes, then pass the resulting IR directly to inference and native generation. Trace the relevant rustc providers and make gaps explicit. Do not feed any per-source compiler answers to the worker.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare owner and expression trees, child ordering, spans, substitutions and generated derives against an independent pinned oracle. Include an unseen control flow edit, changed closure, changed public type, bad path and conflicting loan. Trace the entire worker input and outputs, forbid precomputed local identities or replies. Require progress beyond owner inventories, preserve the first failing node and count blocked owners on rejection.
- [ ] #2 Test original and edited source through importable metadata, caller and execution as far as admitted. Measure GX10 host preparation, metadata, device passes and copies vs the host-projected graph. Keep TASK-171 and earlier coverage gates open until their full criteria are independently proven.
- [ ] #3 Enforce the TASK-171 source-independent allowlist and host query traps cold and warm. At minimum type an original owner and an unseen edited counterpart through device MIR, verifying expression structure and comparing substitutions only after inference. Record partial admission separately. Keep implementation open on rejection.
<!-- AC:END -->
