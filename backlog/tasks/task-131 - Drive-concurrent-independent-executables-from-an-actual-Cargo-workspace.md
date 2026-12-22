---
id: TASK-131
title: Drive concurrent independent executables from an actual Cargo workspace
status: To Do
assignee: []
created_date: '2026-12-22T07:31:00Z'
labels:
  - research
  - wave13
  - native
  - journey
  - concurrency
dependencies:
  - TASK-126
  - TASK-129
priority: high
ordinal: 134000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/compiler-workspace. Test a supplemental Cargo workspace with distinct independent user executables and a common real lexer using the verified native path. Target natural overlap between requests. Preserve the frozen suite separately. Use the existing LPB1 limits until TASK-120 integrates original metadata. Never defeat dependency ordering or credit a direct rustc replay as a Cargo build.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 One Cargo invocation builds and executes eight independent binary targets with distinct package or target identities, one shared lexer dependency and one GPU service. Compare serialized requests, concurrent streams, pristine, disabled and indexed CPU. Attribute CPU-only work and measure readiness, queueing, kernel overlap and end-to-end cold and persistent latency with actual Cargo job limits on GX10.
- [ ] #2 Verify clean build, no-op zero requests, single changed consumer, dependency change and recovery, each against independently fresh output. Preserve argument, artifact and worker identity for simultaneous requests. Reconcile grouped vs stream hypotheses, output quality and the unchanged original coverage gates.
<!-- AC:END -->
