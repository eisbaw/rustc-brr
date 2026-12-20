---
id: TASK-005
title: Prepare differential execution and miscompile reduction on GX10
status: Done
assignee:
  - '@oracle'
created_date: '2026-12-20T18:19:00Z'
updated_date: '2026-12-20T18:57:00Z'
labels:
  - correctness
  - gx10
dependencies:
  - TASK-004
references:
  - PRD.md
priority: high
ordinal: 5000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Create an independent oracle for the selected Rust subset. Compare the CPU control with each candidate and preserve minimized failures.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Exercise branches, calls, loops, generics, integer boundaries, aggregates, memory, drops and ABI crossings. Test rejected features explicitly.
- [x] #2 Compare observable behavior, exit status, symbols, relocations and linked execution. Verify the harness detects a perturbed result.
- [x] #3 Keep inputs, seeds, compiler revisions and reproduction commands for failures. Block timing claims on any unexpected mismatch.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Build a native differential oracle for the TASK-004 kernel plus valid Rust rejection fixtures. Compare control and fork CPU behavior on GX10. Exercise rejection and output mutations, retain a reduced reproducer and provide a separate fail-closed GPU acceptance path for TASK-006.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-004. Follow candidates/resident-mir/README.md first native program. Compare kernel.o linked independently into identical Rust FFI drivers, preserve CALL26 targets on GPU. Aggregates, pointers, memory, drops and unwind are explicit rejection cases until supported. Use -Zvalidate-mir=no, panic abort and overflow checks off. A mismatched output and an unsupported case that silently succeeds must both fail the harness.

GX10 in nix-shell. CPU oracle passed all 68 deterministic ABI pairs, 2 relocated call edges and 4 valid rejection fixtures. Perturbing x + 3 to x + 4 produced exit 1 on input 0 1, expected 3 vs observed 4. Requesting the worker path against the unmodified fork produced exit 1 on silent acceptance of aggregate.rs. Real GPU runs belong to TASK-006.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 just oracle exited 0 on the control vs development CPU compiler across two kernels with 68 seeded and boundary inputs each, 4 CALL26 edges and 4 valid rejection fixtures. A stale first object on the second kernel reproduced stale(0, 1) expected 7 got 3. just oracle --mutate and just oracle --worker /usr/bin/false each exited 1 as required, catching wrong arithmetic and silent acceptance respectively. See runs/oracle/{tmplva0cl1b,tmpl_54kz_f,tmptkadrqe2} on GX10. Every run stores sources, identities, commands and artifacts, plus single-input reproduction on a mismatch. QA reported just e2e exit 0. No GPU backend claimed. TASK-006 must run GPU acceptance and capture its trace.
<!-- SECTION:FINAL_SUMMARY:END -->
