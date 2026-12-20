---
id: TASK-032
title: Replace live rustc MIR dominator computation with batched CUDA on real crates
status: To Do
assignee: []
created_date: '2026-12-20T23:16:00Z'
labels:
  - wave2
  - live-port
  - cfg
  - rustc
dependencies:
  - TASK-031
priority: high
ordinal: 32000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User prioritizes porting the compiler over further timings of tiny offloads. Own candidates/live-mir and the fork. Connect TASK-031 GPU results directly into CfgCache::dominators on ordinary Rust MIR, including borrow checking and codegen consumers. Use a persistent bounded service with independent requests coalesced across compiler threads/crates, exact response binding and fail-closed errors. Keep the protocol usable by more live GPU passes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Actual GPU immediate dominators feed rustc in normal opt-in builds. Skip the CPU algorithm on that path. Validate metadata, exact block indexing and invalidation. In a separate audit mode compare every result to the original including exceptional edges, loops and disconnected blocks. Corrupt and missing worker tests must fail before output.
- [ ] #2 Build and execute the five frozen Cargo packages and additional registry workspace on GX10. Record actual results consumed per graph, launch geometry, batch width, time, hash and CPU remainder in Hyp. Demonstrate use alongside GPU native emission and ordinary LLVM. Keep timing and audit runs distinct.
<!-- AC:END -->
