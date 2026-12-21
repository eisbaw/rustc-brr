---
id: TASK-037
title: >-
  Port layout-aware memory, slices and aggregate calls for a complete stateful
  Rust library
status: Done
assignee:
  - '@memory'
created_date: '2026-12-20T23:46:00Z'
updated_date: '2026-12-21T00:12:00Z'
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
- [x] #1 On GX10, compile the complete unmodified library including all collected mono items into a single GPU-generated native object in the rlib, one upload and one publication. Use matched inlining settings and compare stock and same-fork LLVM. Prove real Rust consumer calls the GPU object. Validate semantics including unwind/abort cases, never erase an unproven assertion.
- [x] #2 Exercise 4 and 22208 byte boundaries, multiple chunks, split/resumed writes, empty slices, mutable alias-safe updates and independently check mod-65521 results. Add non-crate-specific pointer, write and slice cases including negative control. Verify device launches, bytes and native code, timings and limits in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Inspect actual optimized mono bodies and ABI on GX10. Add an indexed layout and memory mode at the optimized MIR cut with on-device address, slice, aggregate, call and panic lowering and one complete native object. Verify with a linked consumer, independent modulus oracle, unrelated mutations and rejection controls, matched release diagnostics, CUDA traces, and regression gates.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Local Nix diagnostic /tmp/qa-adler2.saXR1F9Q/{hint,200,std}.{mir,mono,o,undefined} unmodified 2.0.1 edition 2021 -O -Cpanic=abort -Ccodegen-units=1 -Zcross-crate-inline-threshold=never -Zinline-mir=yes -Zinline-mir-hint-threshold=200. Verify on real pinned GX10. Hint threshold drops core items to leave 3 exports plus internal compute. 29 blocks, 238 locals, bounds assertions, panic. Require general lowering, actual ABI and output parity, ordinary source unmodified. Keep sizes and unsupported features explicit.

H-a0e4ab22 pre-registered. GX10 actual optimized MIR had 254 locals in private compute and 3 ABI-visible methods. GPU3 packs layout sizes and alignments, byte-offset and indexed places, native ABI components and constant provenance. Caller-location queries create fresh allocations per invocation, so retain span-to-alloc identity while packing. Distinct packed tuple fields (7,42) reproduced a device literal-offset defect (14 instead of 49, exit 134), now fixed and verified with native calls. Nested 6eee7fbba released to both GX10 checkouts. Dev stage1 and matched release compiler builds exit 0. Dev consumers passed 78 adler inputs with resumed writes and unrelated stateful loops, real Rust bounds and format panics exited 134.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GX10 runs/whole-memory-u8g5h5gf passed just whole-memory with release 6eee7fbba and pristine control 520023de9. The single 32240-byte upload compiled all four functions of the unmodified adler2 2.0.1 no_std rlib to an 11384-byte native object. Direct calls to all four symbols confirmed in the client. A second unmodified test library exercised six functions including aggregate ABI, dynamic addressing and raw mutable pointer operations. Checks include 78 input cases with independent mod-65521, split/continued/resumed state, expected SIGABRT locations matching both LLVM controls, rejected unwind/unsupported assertions, and a wrong literal caught by the checker. Serial layout was byte-identical. Both library images passed memcheck, synccheck and racecheck. H-a0e4ab22, E-83f57a17, D-0af1e453 include raw timings and costs. The 183552ns device kernel total in a separate replay does not offset the slower cold invocation (359.64ms vs 42.84ms pristine) or the consumer with checks (128.23ms vs 14.33ms). CPU retains optimized MIR, mono queries, layout, metadata and archive. No general Rust, Cargo speed or occupancy claim. Clean restore and fresh registry prep passed. Parallel QA and architecture GO on both commits. GX10 whole-backend, resident-opt, oracle (2 x 68), coverage, cargo-gpu and differential (160 programs, 11360 vectors) all exited 0. TASK-029 and TASK-030 carry hardening and performance follow-ups.
<!-- SECTION:FINAL_SUMMARY:END -->
