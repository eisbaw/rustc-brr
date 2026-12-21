---
id: TASK-044
title: >-
  Compile a complete restricted library from resolved HIR through native ELF on
  device
status: To Do
assignee: []
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T00:27:00Z'
labels:
  - wave3
  - whole-crate
  - frontend
  - hir
dependencies:
  - TASK-039
priority: high
ordinal: 44000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
E-5420b159. The observed schedule reaches 1.60× when MIR and backend events disappear and 2.20× when type_check_crate also disappears. Test a much earlier entry in candidates/whole-hir. Upload resolved definitions, types, spans and expression indices once. Implement device type checking, construction of control flow and MIR, initialization and ownership checks for a defined Rust subset before the resident optimization and backend. Keep diagnostics and metadata correct. Quantify any duplicated CPU semantic work.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compile an entire ordinary Rust library with branches, loops, typed calls, reference or slice use and multiple functions into a linked client. Require actual GPU-produced analysis and MIR to drive emission. A shadow replay is insufficient.
- [ ] #2 Exercise invalid source for type mismatch, use after move or overlapping mutable borrows, and missing initialization. Compare acceptance, source locations and valid executions with rustc. Trace the boundary and report CPU work avoided, remaining work and full costs in Hyp.
- [ ] #3 Start before host full_analysis. Supply names and declared signatures only as type inputs, excluding inferred expression types, borrow results and ready MIR. Require device diagnostic receipts on invalid inputs. Disabling a device check or forging acceptance must make the test fail even if stock rustc rejects. Explain how valid device results feed metadata. Reject unsupported constructs.
<!-- AC:END -->
