---
id: TASK-098
title: Deliver an ordinary Rust tokenization client from the typed GPU compiler
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:50:00Z'
updated_date: '2026-12-22T02:22:00Z'
labels:
  - research
  - wave8
  - journey
  - cargo
dependencies:
  - TASK-095
priority: high
ordinal: 101000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/lexer-delivery. Take the unchanged lexer through the typed worker and export the first_token graph for a stock Cargo dependent using ordinary imports. Bind native definitions to metadata, reject any hidden host analysis and label the exact supported public surface. Use the full stock Token API on the supported route. Scope any metadata adapter explicitly.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Check fresh and edited inputs including a breaking edit and repair, no-op, stale native and metadata controls. Match the baseline consumer including nested payloads, native symbols and trap probes. No replacement implementations of selected local functions in the caller or metadata.
- [x] #2 Record build and runtime quality, CPU cost of encoding, dependency order, physical requests, startup, GPU coverage and limitations against TESTING.md. Do not count this as TASK-069 until the unmodified whole library works.
- [x] #3 Use a separate locked first_token client and editable copy. Include Token.len and Token.kind, all TokenKind, LiteralKind and Base payloads. Attribute derived methods and adapters. Compare changed semantics and repaired builds to independent fresh builds. Keep tokenize and the frozen package separate.
- [x] #4 Bind a trap on the executed symbol to the actual GPU reply, archive member and fresh worker nonce. Trace one upload and final result. Reject hidden CPU MIR on selected bodies. Attribute host metadata work. Limit this to an exploratory client screen.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-9117aa36. Use locked separate Cargo project with original lexer sources on a path dependency. Prove the same stock client imports the emitted graph after host metadata/ABI adaptation. Bind each native object to a fresh device-emitted entry suffix, compare actual archive bytes, adversarial swaps, provider faults, visibility break and repair, semantic edit, fresh and no-op builds. Measure full cargo and executable versus stock and identical CPU.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
H-9117aa36 supported E-70bbf7f3. Stock Cargo accepts the measured nonce-bound native object through a host ABI and metadata adapter for first_token only. Six linked execution probes, all 71 cases, edits and repair, no-op, MIR refusal and previous standalone metadata and native member swaps. 15 actual GPU requests incl two rejections. Fresh Cargo cold 802.49 vs 409.68 stock, shared 539.37 vs 405.44 excluding 203 ms GPU context, runtime 20.50 vs 1.62 ms. No 2× and no claim for tokenize or the whole library.
<!-- SECTION:FINAL_SUMMARY:END -->
