---
id: TASK-179
title: >-
  Eliminate duplicate rustc sessions across native library compilation and
  publication
status: Done
assignee: []
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T14:23:00Z'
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
- [x] #1 Prove exactly which host stages and provider calls are gone, with separate timestamps, source and artifact identity per request. Detect accidental duplicate analysis, mismatched source, metadata drift and reused state across concurrent clients. Check host and device ownership and cold timing at 1 and 8 targets against indexed CPU and GPU and ordinary stock.
- [x] #2 Check original exports, stock generic caller, changed source, invalid input, no-op, interruption between artifact renames, same-target recovery and loader, panic/drop behavior. Do not label host metadata as GPU-produced.
- [x] #3 Require a single TyCtxt per lexer invocation. Report provider executions and cache hits separately by query key, trap premature host answers, inject duplicate analysis and prove publication consumes native results. Isolate the indexed b9b4747 control and experimental caches and output by revision. Pin fork, flags, driver and worker binaries.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Starting with E-6217bc10. Compare a single TyCtxt for HIR projection and publication against the same indexed worker and separate rustc invocations. Keep worker scheduling fixed and measure provider traffic in separate diagnostic runs.

H-f8e450e6 supported. E-82dc56d1 isolated b9b4747 indexed control, E-b089f06a release workspace and E-11184302 clean checkout. 56b056924 private fork guards provider execution and hits in one TyCtxt. Parent d6bd5de and 5d10b8d implement session exchange and verification. Early, duplicate, corrupt native export, metadata drift and malformed lexer probes failed closed. Interrupted after lexer dep-info rename, verified prior generation refused and same-target retry rebuilt only lexer and binary. Generic stock caller, no-op, four changed inputs, loader and cleanup passed. Architecture and QA GO. Nix just e2e 190.6 ms and clean GX10 just lexer-session passed. Personal research only.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Clean release removed 297 duplicate tracked providers across 18 diagnostic pairs. Warm CPU and GPU saved 14.522 and 15.484 ms at one target, 19.171 and 10.348 ms at eight. Matched CPU still leads. Host projection and metadata remain. One of five packages and generated program 3.178x slower than stock.
<!-- SECTION:FINAL_SUMMARY:END -->
