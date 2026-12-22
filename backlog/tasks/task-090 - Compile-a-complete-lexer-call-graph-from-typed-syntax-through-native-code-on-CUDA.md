---
id: TASK-090
title: >-
  Compile a complete lexer call graph from typed syntax through native code on
  CUDA
status: To Do
assignee: []
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:06:00Z'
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
- [ ] #1 Apply the TESTING.md executable proof, including all reachable local callees, source edit, invalid loan and missing-body guards. Recheck the cursor probes, account for every imported runtime function and require stock output on the native caller. Require stock unescape_char or first_token output and trap the device-emitted root and a reachable local callee in disposable copies. The invalid loan must reach the worker.
- [ ] #2 Run GX10 CPU and CUDA comparisons including packing, startup and execution. Preserve a whole-library attempt. Record any ABI adapter or missing metadata, and keep TASK-068 open until the complete library meets its criteria.
<!-- AC:END -->
