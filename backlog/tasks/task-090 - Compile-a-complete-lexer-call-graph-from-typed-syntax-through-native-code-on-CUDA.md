---
id: TASK-090
title: >-
  Compile a complete lexer call graph from typed syntax through native code on
  CUDA
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:46:00Z'
labels:
  - research
  - wave7
  - native
  - analysis
  - backend
dependencies:
  - TASK-089
priority: high
ordinal: 93000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-native. Port projected moves, loans and drops, native layout, instance requests, optimization and emission for the unchanged scan_escape or advance_token call graph. Choose by measured fan-out and uncovered work. Connect the new lowering directly to native code generation and keep the full lexer as the refusal or success control. No prebuilt local code, host queries or intermediate handoffs. If unrelated roots fail, preserve TASK-089 unmet. Record verified complete graph membership in Backlog before replacing this dependency with TASK-088 via the CLI. This exception requires all chosen bodies to pass the TASK-089 lowering checks.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Apply the TESTING.md executable proof, including all reachable local callees, source edit, invalid loan and missing-body guards. Recheck the cursor probes, account for every imported runtime function and require stock output on the native caller. Require stock unescape_char or first_token output and trap the device-emitted root and a reachable local callee in disposable copies. The invalid loan must reach the worker.
- [x] #2 Run GX10 CPU and CUDA comparisons including packing, startup and execution. Preserve a whole-library attempt. Record any ABI adapter or missing metadata, and keep TASK-068 open until the complete library meets its criteria.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-327fd3db. E-971bde29 and lexer-mir-9dnu35c8. Verified call graph 22 calls 42 with closure 23, 42 calls 40, 40 calls 37 38 39 50 with closure 41, 38 calls 37. Nine bodies 347 expressions, 52 pattern decisions. Follow through into native instructions and ELF in a single submission. Compare edited and unchanged against independently compiled pristine code, traps and device loan rejection.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pilot static reachability on E-23be38d7 QIN4+QIN3 by local identities, closure and method targets suggests scan_escape as first execution target (6 bodies with 291 expressions, unescape_char to it reaches 9 bodies with 347). first_token reaches 28 with 1019 and two unclassified calls. Recheck all implicit edges and runtime uses against actual MIR before accepting a complete call graph.

E-aeb75b1c confirms the 9 reachable bodies, including 23 and 41 as callbacks to generic APIs, and 347 expressions. Same ABI scope and rejection tests as planned.

E-d3614b8a, H-327fd3db. Stage1 8cbb4f83. Shared unicode_xid rlib for projection and pristine executable. Added raw quote to exercise the ninth callee, checked all nine trap copies on both source variants. Initial controls matched 39 cases before that expansion. Negative controls include mismatched core identity, fresh 41, E0502 and paired projections. Object ownership scoped to pinned intrinsic and loan shapes.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Typed CUDA compiler emits nine executing AArch64 functions in one resident region, 347 expressions from real lexer, no native imports. 40 inputs match stock including edit, both E0499 spans 1035..1045. Whole crate refuses constant 9. GPU 3308 µs warm vs CPU 357, stock execution 981 µs vs 8765, worker process 301 ms plus CPU projection 58. Private ABI and no metadata, original library and Cargo tasks remain open.
<!-- SECTION:FINAL_SUMMARY:END -->
