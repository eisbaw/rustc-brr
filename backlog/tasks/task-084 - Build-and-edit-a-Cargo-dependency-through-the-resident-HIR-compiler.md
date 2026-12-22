---
id: TASK-084
title: Build and edit a Cargo dependency through the resident HIR compiler
status: To Do
assignee: []
created_date: '2026-12-22T00:11:00Z'
updated_date: '2026-12-22T00:13:00Z'
labels:
  - research
  - wave6
  - journey
  - cargo
dependencies:
  - TASK-083
priority: high
ordinal: 87000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-client. Wire a selected supported Rust library into a normal offline Cargo build via the pinned fork. Keep dependencies and binary stock. Instrument actual native requests and CPU work. This is a separate successful journey next to the full-lexer failure control. Use a focused Nix Just recipe per TESTING.md on the verified release pair with rebuilt workers, pinned dependency bytes, cargo --frozen and fresh targets.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare clean build, signature break with unchanged caller (must fail), repair and no-op against fresh stock. Prove dirty selected requests, actual worker identities, executed symbols and archive member. Zero physical requests for fresh units. Reject a missed submission and wrong sysroot. Invalidate or refuse a same-path worker swap. No extern adapter, prebuilt library or selected CPU fallback.
- [ ] #2 On GX10 time one-shot Cargo from launch through link against pristine, disabled and same-algorithm CPU on the same supported crate. Include startup, shutdown, packing, compilation, metadata, packaging and linking. Report persistence separately only if a real QIN service exists. Recheck frozen compiler coverage independently and keep TASK-069 open until its real workload succeeds.
<!-- AC:END -->
