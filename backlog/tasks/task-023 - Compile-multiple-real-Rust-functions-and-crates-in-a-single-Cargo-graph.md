---
id: TASK-023
title: Compile multiple real Rust functions and crates in a single Cargo graph
status: Done
assignee:
  - '@real2'
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T22:15:00Z'
labels:
  - wave2
  - real-rust
  - coverage
dependencies:
  - TASK-022
priority: high
ordinal: 23000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Own candidates/real-rust. Increase coverage beyond one lexer leaf. Add a separate pinned offline workload using unmodified published dependencies such as regex-syntax and rustc_lexer. Generalize mixed GPU selection, control flow and ABI handling based on real MIR. Do not edit frozen v1.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Compile at least two unmodified registry libraries using GPU code in the same Cargo graph and multiple functions in one library. Prove real new MIR forms, GPU archive bytes, Rust symbol resolution, actual CPU consumers and independent boundary results. Exercise ordinary Cargo metadata, edited rebuilds, rejected selectors and CPU controls.
- [x] #2 Report selected functions and all remaining CPU work, include broader rollout counts over the frozen graph, test malformed/unsupported paths, profile dispatch and record a Hyp assessment. Keep existing oracles green.
- [x] #3 Capture per-request bytes and identities safely under concurrent Cargo builds. Reject swapped responses. Exercise all byte and Unicode inputs for new predicate ABIs. Keep the selection and deterministic indexing separate from per-body packing.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Exercise a locked two-registry workload with current selectors before enabling multiple leaves. Extend scalar MIR, byte ABI and GPU dispatch. Compare captured native archives and all scalar inputs with the no-inline LLVM control, verify clean edits and existing corpus, retain Hyp observations.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Cached regex-syntax 0.8.12 provides is_word_byte and is_meta_character. Add a same-fork LLVM control preserving selection-related inline restrictions to isolate lost inlining.

Use at least two dependency-independent GPU-eligible libraries so Cargo has an opportunity for overlap.

Red GX10 build failed at the original single selector. The new fork 63bf0cb32 emits GPU5 for four functions including the regex escape predicate and its selected callee. Clean restore and fast-forward of both GX10 forks passed. Existing oracle, coverage, cargo-gpu and differential (160 programs and 11360 vectors) exited 0. QA reports just e2e 3/3 and just test 17/17. GX10 just prepare and just real-rust exited 0. See runs/real-rust-dbjd1rhe and Hyp D-9a43bb3f, E-8fcc7771 and E-b4bfb091. Two warm submissions arrived 276.8 ms apart. Frozen v1 remains one mixed artifact of 32. The export check rejects cross-symbol swaps, but a stale object with identical exports still requires independent parity checks.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Locked registry workspace, multi-root mixed rlibs, matching LLVM control, byte ABI, unsigned comparisons and selected direct calls tested on GX10. Hyp H-6e12b852 supported for bounded coverage. The instrumented single trials give no speedup conclusion.
<!-- SECTION:FINAL_SUMMARY:END -->
