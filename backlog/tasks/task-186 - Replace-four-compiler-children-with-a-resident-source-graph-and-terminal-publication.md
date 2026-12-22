---
id: TASK-186
title: >-
  Replace four compiler children with a resident source graph and terminal
  publication
status: To Do
assignee: []
created_date: '2026-12-22T15:57:00Z'
labels:
  - research
  - wave21
  - native
  - cuda
  - compiler
dependencies:
  - TASK-183
priority: high
ordinal: 189000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-source. Attack the host time before and between worker calls. Compile Unicode, the literal input, lexer and consuming Rust binary from original module bytes in one resident dependency graph. Retain all reachable MIR, library data and relocations through executable emission. Start from known device frontends. Accept the new module frontend if available, keep any projected input as a separate identified control.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Require a native AArch64 executable and observable changes from edits to each of the four units. Prove the source-only path by trapping host compiler opens, callbacks, precomputed local identities and cached products. Reject incomplete answers before publication. Explicitly classify any missing unit, adapter, metadata or runtime. Preserve original TASK-067, TASK-069 and TASK-115 gates.
- [ ] #2 Compare complete latency with matched CPU and pristine rustc at 1 and 8 graphs, including host and worker startup and all ingress, publication and execution checks. Report hardware overlap and memory. Separate direct graph results from real Cargo elapsed time. Retain negative results if blocked.
<!-- AC:END -->
