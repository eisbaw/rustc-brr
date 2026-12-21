---
id: TASK-050
title: Port generic calls and layout computation into the source compiler
status: To Do
assignee: []
created_date: '2026-12-21T10:40:00Z'
labels:
  - wave4
  - whole-crate
  - compiler
  - types
dependencies:
  - TASK-049
priority: high
ordinal: 51000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-types to replace GPU6’s CPU-generated candidate dictionary for source compilation. Resolve local types and trait-free generic functions under explicit Copy bounds, compute aggregate and enum layouts, infer substitutions and discover reachable specialized bodies on device. Keep the whole source pipeline resident.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile unchanged choose.rs from whole-instances and a new fixture with nested calls, unreachable templates, closures and two distinct concrete layouts. Compare every reachable instance, layout and observable return with independent rustc diagnostics and linked clients. Distinguish required host-provided target ABI constants from device-derived decisions.
- [ ] #2 An absent generic edge, incompatible substitution and bad enum tag must fail the acceptance check. Verify no precomputed instance list, field offsets or body types enter the request. Record trace and matched timings in Hyp.
<!-- AC:END -->
