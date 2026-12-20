---
id: TASK-022
title: Profile real Cargo frontends and inventory MIR across the frozen suite
status: To Do
assignee: []
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T21:55:00Z'
labels:
  - wave2
  - profiling
  - frontend
dependencies:
  - TASK-021
priority: high
ordinal: 22000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Locate work large enough for a 2× build win. Instrument separately from latency. Use existing control, self-profile and Cargo traces on GX10. Establish a reusable profiling command and real input inventory for the new candidates. See TESTING.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run fresh release diagnostics on all five packages. Separate frontend, MIR construction, borrow checking, MIR preparation, mono, LLVM and link where observable. Attribute overlapping work once and retain unknowns.
- [ ] #2 Measure the available parallel work across crates, functions and blocks using actual MIR or query data. Store profile hashes, counts, candidate opportunities and a sensitivity model in Hyp. Reject missing or mismatched traces.
- [ ] #3 Retain machine-readable per-body MIR CFGs for GPU analysis with stable crate/body identity and explicit exclusions. Pin alternate candidate headers and workloads, reject stale source/binary or compiler-role mismatches. Allow verified fork profiling without silently resetting RUSTC to pristine.
<!-- AC:END -->
