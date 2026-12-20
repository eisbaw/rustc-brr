---
id: TASK-023
title: Compile multiple real Rust functions and crates in a single Cargo graph
status: To Do
assignee: []
created_date: '2026-12-20T21:53:00Z'
updated_date: '2026-12-20T21:55:00Z'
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
- [ ] #1 Compile at least two unmodified registry libraries using GPU code in the same Cargo graph and multiple functions in one library. Prove real new MIR forms, GPU archive bytes, Rust symbol resolution, actual CPU consumers and independent boundary results. Exercise ordinary Cargo metadata, edited rebuilds, rejected selectors and CPU controls.
- [ ] #2 Report selected functions and all remaining CPU work, include broader rollout counts over the frozen graph, test malformed/unsupported paths, profile dispatch and record a Hyp assessment. Keep existing oracles green.
- [ ] #3 Capture per-request bytes and identities safely under concurrent Cargo builds. Reject swapped responses. Exercise all byte and Unicode inputs for new predicate ABIs. Keep the selection and deterministic indexing separate from per-body packing.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Cached regex-syntax 0.8.12 provides is_word_byte and is_meta_character. Add a same-fork LLVM control preserving selection-related inline restrictions to isolate lost inlining.

Use at least two dependency-independent GPU-eligible libraries so Cargo has an opportunity for overlap.
<!-- SECTION:NOTES:END -->
