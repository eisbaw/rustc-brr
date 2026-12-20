---
id: TASK-037
title: >-
  Port layout-aware memory, slices and aggregate calls for a complete stateful
  Rust library
status: To Do
assignee: []
created_date: '2026-12-20T23:46:00Z'
updated_date: '2026-12-20T23:46:00Z'
labels:
  - wave2
  - backend
  - memory
  - whole-crate
dependencies:
  - TASK-036
priority: high
ordinal: 37000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Extend the whole GPU compiler to handle stateful ordinary Rust code that uses pointers, slice metadata, direct calls to local routines, mutable state, aggregates, field layouts and loops. Target the unmodified adler2 2.0.1 no_std library. Keep the whole backend resident. No CPU instruction selection, precomputed assembly, crate-specific lowering, per-query overhead or per-function fallback.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 On GX10, compile the complete unmodified library including all collected mono items into a single GPU-generated native object in the rlib, one upload and one publication. Use matched inlining settings and compare stock and same-fork LLVM. Prove real Rust consumer calls the GPU object. Validate semantics including unwind/abort cases, never erase an unproven assertion.
- [ ] #2 Exercise 4 and 22208 byte boundaries, multiple chunks, split/resumed writes, empty slices, mutable alias-safe updates and independently check mod-65521 results. Add non-crate-specific pointer, write and slice cases including negative control. Verify device launches, bytes and native code, timings and limits in Hyp.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Local Nix diagnostic /tmp/qa-adler2.saXR1F9Q/{hint,200,std}.{mir,mono,o,undefined} unmodified 2.0.1 edition 2021 -O -Cpanic=abort -Ccodegen-units=1 -Zcross-crate-inline-threshold=never -Zinline-mir=yes -Zinline-mir-hint-threshold=200. Verify on real pinned GX10. Hint threshold drops core items to leave 3 exports plus internal compute. 29 blocks, 238 locals, bounds assertions, panic. Require general lowering, actual ABI and output parity, ordinary source unmodified. Keep sizes and unsupported features explicit.
<!-- SECTION:NOTES:END -->
