---
id: TASK-006
title: Port the whole runtime MIR through AArch64 object path in resident-mir
status: To Do
assignee: []
created_date: '2026-12-20T18:20:00Z'
labels:
  - port
  - resident-mir
dependencies:
  - TASK-004
references:
  - PRD.md
priority: high
ordinal: 6000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implement one coherent compiler change in candidates/resident-mir/rust. Internal interfaces can change together. Deliver the entire path for a declared Rust subset before optimizing individual passes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Drive compilation from the fork. Transfer indexed runtime MIR and facts, perform middle-end transforms, specialization and lowering, select instructions, compute liveness, allocate registers and emit relocatable AArch64 objects on GPU.
- [ ] #2 Link and run a Rust program with calls, control flow and generics on GX10. Trace residency, CPU services and allocations. Fail visibly on unsupported input. No silent LLVM codegen.
- [ ] #3 Expose one opt-in invocation, retain normal rustc as the oracle and make the revision reconstructible on both hosts.
<!-- AC:END -->
