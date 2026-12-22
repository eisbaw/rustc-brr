---
id: TASK-148
title: >-
  Compile the real Rust consumer and original lexer exports in one native
  service
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T09:39:00Z'
labels:
  - research
  - wave16
  - native
  - compiler
  - coverage
dependencies:
  - TASK-144
  - TASK-145
priority: high
ordinal: 151000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/original-program. Extend the combined TASK-124 experiment to take original imported closures, generics and traits from LRM1. Move the entire consuming binary backend to the same GPU context as the original lexer. Keep CPU entry stages explicit. Test the actual frozen release package. Do not rely on the erased callback ABI.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Bridge actual monomorphized consumer MIR and native unwind and link obligations. Validate the original paths in stock/LLVM, indexed CPU and GPU cases. Reject missing calls, wrong symbol owners, swapped dependency and silent fallback. Check E0597 and unwinding after acquiring input.
- [x] #2 Capture placement, guard boundaries, intermediates, link selection, device time and host time. Measure readiness and blockers across all four crates. Reconcile results against E-99809429. Record exact failed owner and remaining port if unable to emit the whole client.
- [x] #3 Use just original-program. Verify stage1 pins, both sysroots and worker hashes before measurement. Reject a stale worker and missing consumer reply. Check one device trace and terminal transfer per selected unit with one CUDA context. Reconcile per-CGU substituted keys, shims and drop glue as in TASK-124. Scope native client coverage to the iterator chain, check generic callbacks separately with stock. Prove one drop on forced unwind and zero artifacts for E0597.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Start with original client specialization. Replay the Cargo dispatch from E-99809429 against the actual original archive to find unsupported operations. Then port missing operations, measure and verify the combined service. Keep the old comparison and unsupported cases.

GX10 original-program-jd_2tirl E-bc951fc9. Native original MIR publication and consumer GPU7 share one CUDA service in dependency order. 104 fresh targets with compiler, rustc_lexer, unicode_xid, bench_input. Consumer 6 CGUs 60 placements 58 functions 6 shims 18 imports. Matched LLVM inventories, checked original first_token only, ELF and unwind, rejected mismatched placement, linked BL, stale worker, missing or wrong response and swapped dependency. Stock callback checks independent. Initial E0597 probe was missing opt-level and explicit bin, corrected and verified zero requests and artifacts. Typed forced unwind after acquiring input dropped once. Parallel QA and architecture review led to continuous cold start timing and an immediate blocking wait clock. Nix just e2e exit 0.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-9352b619 supported for this native boundary. Consumer dispatch through exit fell from 114–133 ms in E-99809429 to about 90–92 ms in the two-unit warm build. Same-run stock consumer with native library was 110–112 ms. Host link alone measured 42–56 ms in separate diagnostic, exceeding 40.5 ms total target. Persistent GPU 265/272 ms versus 405 stock, 247/286 matched CPU. GPU cold 568/577 ms vs 407 stock. Runtime about 3.2 times stock. No 2x or 10x. Host front ends, consumer optimized MIR, metadata, two other crates and linking remain. No general ABI or dynamic dispatch claim.
<!-- SECTION:FINAL_SUMMARY:END -->
