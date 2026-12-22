---
id: TASK-178
title: >-
  Lower original lexer source into the complete device expression and resolution
  graph
status: In Progress
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T15:16:00Z'
labels:
  - research
  - wave20
  - native
  - source
  - hir
dependencies:
  - TASK-175
priority: high
ordinal: 181000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-front. TASK-171 inventoried 74 owners and typed zero. Replace host QIN4 construction with a device parser, expansion, binding and path resolution from the actual source bytes, then pass the resulting IR directly to inference and native generation. Trace the relevant rustc providers and make gaps explicit. Do not feed any per-source compiler answers to the worker.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Compare owner and expression trees, child ordering, spans, substitutions and generated derives against an independent pinned oracle. Include an unseen control flow edit, changed closure, changed public type, bad path and conflicting loan. Trace the entire worker input and outputs, forbid precomputed local identities or replies. Require progress beyond owner inventories, preserve the first failing node and count blocked owners on rejection.
- [ ] #2 Test original and edited source through importable metadata, caller and execution as far as admitted. Measure GX10 host preparation, metadata, device passes and copies vs the host-projected graph. Keep TASK-171 and earlier coverage gates open until their full criteria are independently proven.
- [x] #3 Enforce the TASK-171 source-independent allowlist and host query traps cold and warm. At minimum type an original owner and an unseen edited counterpart through device MIR, verifying expression structure and comparing substitutions only after inference. Record partial admission separately. Keep implementation open on rejection.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Build a byte-only source worker reusing device token, owner and scope tables. Carry expression trees, local resolution and constraints directly into a device MIR and AArch64 emitter. Compare GX10 with identical CPU logic, stock HIR, stock execution and measured host-projected builds. Record actual first failures, diagnostic positions and remaining substitutions and publication gaps.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-0c87868c F-cda211cf. No answers from host. Keep partial typing, native execution, complete replacement and Cargo delivery distinct.

E-cb605b18 at a6c8e471. Nix just lexer-front on pinned GX10. Original 74 paths and spans, 55 parsed including two generated Clone bodies, 11 reach private scalar MIR and GPU-generated ELF, 63 blocked. First failure TokenKind Clone at lib.rs 265, then unresolved expansions, signatures and byte_from_char. HIR graph, THIR signatures and selected substitutions on accepted owners only. Raw upload 28152 B and one diagnostic/artifact reply 613208 B, cold/warm traps. Nine executable source cases with archived stock adapter, including edited branch cutoff, public signature, whitespace and closure predicate. All four global invalid inputs refuse publication. E0277 position still differs. Full metadata and private ABI replacement remain open. No original Rust metadata or full raw Cargo executable. Keep AC1/2 open pending complete owner comparison and full original publication. Compare metadata with E-8f960813 separately.
<!-- SECTION:NOTES:END -->
