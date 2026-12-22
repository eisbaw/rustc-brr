---
id: TASK-187
title: >-
  Generate cross-crate Rust metadata from the same resident bodies as native
  code
status: In Progress
assignee: []
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T23:46:00Z'
labels:
  - research
  - wave21
  - native
  - metadata
  - abi
dependencies:
  - TASK-183
priority: high
ordinal: 190000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-publish. Continue TASK-074 and TASK-149. Reuse device type, instance, allocation and MIR tables for both Rust metadata and code. No CPU sidecar generation of omitted rows. Keep projected and raw entry points separate.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use pinned stock readers and an unmodified downstream generic client. Compare reachable definitions, full substitutions, allocations, CTFE, captures, unwind, ABI and caller dispatch. Trace the 31 surplus instances and 14 attribute discrepancies from E-05c21fc9. Trap host synthesis. Check source edits, stale metadata and interrupted publication. Require separate metadata-only and combined rlib outputs from frozen device bytes. Write an unseen caller after the freeze. Reject missing MIR. Preserve the TASK-074 itertools requirement.
- [x] #2 Measure GX10 host preparation, metadata, device and complete library cost against the fused host control. Require stock import, execution and caller edits before admission. Preserve first incompatible record, affected consumers and remaining upstream gates on rejection.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Start from the isolated E-05c21fc9 projected export. Test attribute inference from actual specialized MIR fragments on device, keeping the raw graph path separate and the stock encoder as post-export diagnostic only.

15665d05 H-fd4a2d3e E-48435c59. Final instruction analysis corrected Base::cmp and reduced combined usage differences 14 to 13 across both policies and sources. CPU/GPU bytes match. Stock unseen callers passed and isolated first publication rejected cancellation and stale metadata, then retried. Warm projected typed CPU/GPU workers 1.820/4.319 ms, resolved 2.031/7.338 ms. Host projection and encoding remain. Next investigate Cursor::chars, 31 surplus client specializations, original raw graph and further crates. No full metadata, live replacement or stock code quality claim.

GX10 a1eb43a7 and 36a843a5. Retain the failed initial screen E-f1d89643. E-e3a1b690 interleaved original and edit improved all 32 warm worker pairs by 26–27% at the median. E-48252cca complete projected lexer library medians stock 191.311, matched CPU 47.134, prior GPU 54.002 and parallel GPU 51.958 ms. Host preparation 28.442 ms, exchange 7.704 including 5.633 worker, finish 15.676 including 3.872 metadata. CUDA startup 196.75 excluded. Stock generic consumers ran including unseen const lengths, source edit, stale-object rejection and retry. E-69ba1749 stock combined readers found 13 attribute mismatches starting with owner 17 Cursor::chars [4,0] expected vs [12,0]. multi and novel add 14 and 17 keys (18 distinct). Reject admission. AC1 remains open for substitutions, unwind, ABI, capture and original source parity, no host synthesis and TASK-074 itertools. No Cargo or generated program quality win.
<!-- SECTION:NOTES:END -->
