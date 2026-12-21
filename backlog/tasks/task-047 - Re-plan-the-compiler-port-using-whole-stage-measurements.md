---
id: TASK-047
title: Re-plan the compiler port using whole-stage measurements
status: Done
assignee:
  - '@codex'
created_date: '2026-12-21T00:25:00Z'
updated_date: '2026-12-21T10:44:00Z'
labels:
  - wave3
  - whole-crate
  - planning
  - research
dependencies:
  - TASK-046
priority: high
ordinal: 47000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Re-plan task. Write no feature code. Re-invoke phase2-backlog-snowball with PRD.md, TESTING.md, Hyp results and this wave’s notes. Decide the next boundary from observed critical paths and code quality. This experiment warrants one wave at a time.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Update TESTING.md, review measured viability in Hyp and create testable dependency-ordered tasks in Backlog with a user journey and end-of-wave hardening. Finish with a self-describing re-plan task unless the scope has become firm. Keep execution separate.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Anchor the next experimental wave in final GX10 evidence, distinguish object throughput from accepted Cargo performance, update the tests and commission independent architecture, QA and tooling reviews of the proposed tasks. Keep the new wave separate from implementation.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-045 E-e13a6bf3, E-3030dbb9. Cold first request waits 109.28 ms and teardown costs 105.34 ms. Eliminating both selected libraries gives 1.154× modeled suite speed if four unselected packages at parity. Increase graph coverage, preserve generated quality and isolate CPU-only args-cli regression before a default recommendation. Persistent compiler 1.257×, suite interval still includes parity.

Include in next wave source hardening. TASK-046 review found source.rs opens before regular-file check, FIFO named input.rs can block with no writer. Nonblocking descriptor test with timeout needed. Preserve trusted local worker qualifier. validate_object checks header, section extents/order and text flags, not independent linked table indices, symbols or relocations.

Include in next wave end hardening. TASK-046 new fragment overflow flag now covers all mode selectors after 32-arm large-key switch and 6×128-byte indirect arguments trapped the old worker. Add exact-fit and relocation-only exhaustion negatives, failed-neighbor checks specifically for wide arguments. CUDA device errors still terminate the process, only ordinary unsupported requests recover.

TASK-046 E-f623f2c0 supersedes the earlier numerical estimates for the hardened tree. Cold suite 0.934× [0.908,0.965], persistent 1.044× [1.008,1.076]. Compiler package 0.757× cold and 1.316× warm. Queue first 118.85 ms, shutdown 104.20 ms. Complete removal of the two selected units yields only 1.148× modeled suite speed if others stay at parity. All cold runtime upper bounds exceed 1.05. CPU-only args-cli no longer excludes parity, while generic public edit speedup was 0.966× [0.894,0.987]. E-71e4e698 documents 16-library source warm 16.225× with no metadata or link, HIR cold Cargo 2.159× versus stock yet 1.007× versus matched LLVM, and no kernel overlap in either natural pair. E-07e58f87 retains GPU4 adler2 runtime 43.39× stock. Consider graph-wide crate coverage, quality, real Cargo-ready source metadata, conservative two-phase borrows, let/control-flow overflow parity and bounded long-chain liveness stress. Keep the Cargo UTC epoch and the negative shifted-clock guard.

A-0fb6b48c finds the measured configuration falsified under F-8b6495fd. E-f623f2c0 limits the two-library opportunity, E-71e4e698 motivates transfer of the entire source pipeline into Cargo, E-07e58f87 requires a native quality investigation. TESTING.md in 6fd017b fixes the new oracles. No wire freeze or external publication in this experimental wave. Architecture, QA and tooling issued GO after distinguishing fresh/dirty units and constant-only metadata, testing selected multi-file, API, worker replacement and template invalidation, separating stock inlining from matched controls, and splitting executable and dependency ownership. Begin with TASK-048. Keep this plan separate from execution.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Reviewed and recorded TASK-048 through TASK-058 including TASK-055.01 and TASK-055.02. Source-derived Rust interfaces, native code quality and broader coverage converge on a clean Cargo journey, hardening and a new planning boundary.
<!-- SECTION:FINAL_SUMMARY:END -->
