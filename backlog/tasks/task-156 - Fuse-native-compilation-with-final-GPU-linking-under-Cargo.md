---
id: TASK-156
title: Fuse native compilation with final GPU linking under Cargo
status: To Do
assignee: []
created_date: '2026-12-22T10:10:00Z'
updated_date: '2026-12-22T10:11:00Z'
labels:
  - research
  - wave17
  - native
  - linker
  - cargo
dependencies:
  - TASK-155
priority: high
ordinal: 159000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/program-linked. Keep the final native consumer object resident through the GPU link, admit only the current Cargo-selected libraries. Preserve dep-info and real command behavior. Measure the unmodified four-unit compiler package under the frozen rules, labeling any new runtime separately.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Fresh cold and persistent paired three-group screen after warmup. Compare stock, same runtime host linker, matching CPU and device links. Check no-op, independently primed edits and fresh edited references, broken API and repair. Account for all workers, projections, metadata and link. Prove a wrong library or policy invalidates or fails.
- [ ] #2 Keep all failures. Require the actual dependent program to run and unwind, inspect runtime and size, check transfers and independent symbol origin. No frozen-suite or production claim from a changed runtime.
- [ ] #3 Use a clean GX10 checkout via lexer-replay/restore.sh and rebuilt pinned workers. Retain the unchanged GNU control and identical object comparisons. Require no readback of intermediate consumer objects or host linker. Pin the prior MIR mode and reject inherited overrides unless TASK-153 is complete before enabling cleanup.
<!-- AC:END -->
