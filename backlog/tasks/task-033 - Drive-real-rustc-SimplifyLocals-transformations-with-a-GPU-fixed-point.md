---
id: TASK-033
title: Drive real rustc SimplifyLocals transformations with a GPU fixed point
status: To Do
assignee: []
created_date: '2026-12-20T23:16:00Z'
labels:
  - wave2
  - live-port
  - mir
  - optimization
dependencies:
  - TASK-032
priority: high
ordinal: 33000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/live-locals plus the fork. Move the decision to remove local assignments and compact locals onto the GPU for ordinary MIR. Extend the live service and honor rustc's current UsedLocals semantics. The device result must directly change the optimized body passed to code generation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify identical retained statements and final local mapping against unmodified SimplifyLocals in audit mode. Test transitive dead chains, cycles, projections, drops, indirect writes, and debug info. Check a deliberate wrong local decision and service failure. Disable CPU analysis on the live path.
- [ ] #2 Build and execute the five frozen workloads plus real registry graph on GX10. Record actual changed bodies, assignments and locals removed, batching and kernel metrics, remaining CPU phases, verification and clean build times in Hyp. Combine with live dominators and supported GPU emission.
<!-- AC:END -->
