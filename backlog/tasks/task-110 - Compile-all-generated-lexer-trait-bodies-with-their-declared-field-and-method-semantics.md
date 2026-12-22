---
id: TASK-110
title: >-
  Compile all generated lexer trait bodies with their declared field and method
  semantics
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T03:40:00Z'
updated_date: '2026-12-22T04:10:00Z'
labels:
  - research
  - wave10
  - native
  - traits
dependencies:
  - TASK-108
priority: high
ordinal: 113000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Build candidates/lexer-derives as a whole generated-method graph from the unmodified typed module. Start at the current fmt refusal. Use actual indexed HIR and resolved core choices. Retain the iterator graph in the same submission. Preserve the measured selector controls, verify branch fixup metadata and zero-immediate edges before extending its instruction vocabulary.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Reconstruct the original stock inventory in TESTING.md. Check all 21 generated definitions, 527 expressions and 103 calls alongside the 30-body iterator. Match bodies, patterns and trait obligations. Distinguish erased assertions from emitted functions. Reject missing methods and stale fields without partial objects.
- [x] #2 Execute the generated methods on representative variants including ordered payloads and formatting against stock. Include compact and alternate Debug, execution traps, a declaration edit and a semantic invalidation. Identify every shim. Measure single CPU and CUDA wall, bytes and resident stages on GX10.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Lower all 21 generated definitions alongside the 30-body iterator in one QIN5 submission. Compare full stock THIR inventory, typed LIR and generated execution with a declaration rename, missing method and invalid field controls. Identify the private ABI and runtime formatting primitives.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-fdd77ac5 and E-710479ac. One QIN5 submission covers 21 generated definitions and iterator, 51 bodies including two assertions and sentinel. 209 renderings and all 19 execution traps passed with two XID shims and a generic formatting sink. Rename changed the expected value. Missing and stale controls reject. Hardened local and call fixups. 13 kernels. Original 1316 us GPU vs 684 us CPU warm. Final assembly remains serial. Host typed profile, private ABI only.
<!-- SECTION:FINAL_SUMMARY:END -->
