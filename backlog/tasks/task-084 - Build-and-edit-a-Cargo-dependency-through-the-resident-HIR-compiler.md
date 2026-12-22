---
id: TASK-084
title: Build and edit a Cargo dependency through the resident HIR compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T00:11:00Z'
updated_date: '2026-12-22T00:48:00Z'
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
- [x] #1 Compare clean build, signature break with unchanged caller (must fail), repair and no-op against fresh stock. Prove dirty selected requests, actual worker identities, executed symbols and archive member. Zero physical requests for fresh units. Reject a missed submission and wrong sysroot. Invalidate or refuse a same-path worker swap. No extern adapter, prebuilt library or selected CPU fallback.
- [x] #2 On GX10 time one-shot Cargo from launch through link against pristine, disabled and same-algorithm CPU on the same supported crate. Include startup, shutdown, packing, compilation, metadata, packaging and linking. Report persistence separately only if a real QIN service exists. Recheck frozen compiler coverage independently and keep TASK-069 open until its real workload succeeds.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use H-4f1674a2 on the newly importable HIR4 library and ordinary stock Cargo dependency with pristine client. Require fresh submissions, signature mismatch, repair, clean no-op, same-path replacement refusal, wrong sysroot and missed dispatch controls. Charge all costs and repeat the full-lexer failure on the verified pair.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-4f1674a2. Support the narrow public root scalar library of TASK-083 and add an argument to mix for the breaking change. Keep --sysroot pinned and use fresh captures. The disabled control needs matching compiler for whole graph since E-cec501d7 shows pristine rejects disabled output.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-0559509c five paired GX10 rounds, one-shot Cargo 709.573 ms GPU vs 182.629 ms CPU, 169.347 disabled and 160.545 pristine. Confirmed edit, E0061, repair, zero submissions on reuse, worker hash, stale substitution and wrong sysroot. Harness guards executable identity before launch. E-e0c7fb3a full graph still fails and remains TASK-069. H-4f1674a2 supported on scoped library only.
<!-- SECTION:FINAL_SUMMARY:END -->
