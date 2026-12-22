---
id: TASK-179
title: >-
  Eliminate duplicate rustc sessions across native library compilation and
  publication
status: To Do
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:03:00Z'
labels:
  - research
  - wave20
  - native
  - rustc
  - metadata
dependencies:
  - TASK-175
priority: high
ordinal: 182000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-session and the private compiler fork. Profile the two rustc_driver calls around the native lexer. Enter a single session for required input, native validation, metadata and archive publication. Retain the current shared library driver as a control. Remove repeat compiler work and unnecessary host intermediate files while preserving real metadata and query guards.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prove exactly which host stages and provider calls are gone, with separate timestamps, source and artifact identity per request. Detect accidental duplicate analysis, mismatched source, metadata drift and reused state across concurrent clients. Check host and device ownership and cold timing at 1 and 8 targets against indexed CPU and GPU and ordinary stock.
- [ ] #2 Check original exports, stock generic caller, changed source, invalid input, no-op, interruption between artifact renames, same-target recovery and loader, panic/drop behavior. Do not label host metadata as GPU-produced.
- [ ] #3 Require a single TyCtxt per lexer invocation. Report provider executions and cache hits separately by query key, trap premature host answers, inject duplicate analysis and prove publication consumes native results. Isolate the indexed b9b4747 control and experimental caches and output by revision. Pin fork, flags, driver and worker binaries.
<!-- AC:END -->
