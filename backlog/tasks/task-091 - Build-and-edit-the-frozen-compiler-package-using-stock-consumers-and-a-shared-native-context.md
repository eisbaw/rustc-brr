---
id: TASK-091
title: >-
  Build and edit the frozen compiler package using stock consumers and a shared
  native context
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:26:00Z'
labels:
  - research
  - wave7
  - native
  - cargo
  - journey
dependencies:
  - TASK-087
priority: high
ordinal: 94000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/stock-graph. Run normal frozen Cargo with a scoped wrapper selecting actual unicode-xid and rustc_lexer for the stock-compatible whole backend. Keep the consuming binary pristine. Compare serialized, shared and one-shot compilation, charging all costs. The two dependencies form a chain. Measure real overlap, including zero.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Time clean unmodified Cargo builds. On a primed graph change bench-input BIAS and verify a valid caller and zero GPU requests. Separately break the selected library signature on a path copy, require the unchanged caller to fail and repaired client to pass. Check no-op, nonces, worker identity, dirty submissions, actual archived bytes and executable. Reject stale or missing delivery.
- [x] #2 Apply TESTING.md timing protocol for a short screen. Include matching policy LLVM, disabled, pristine and same-algorithm controls where available. Report runtime quality, cold and persistent latency, actual queue widths and how much is due to the hardware.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
H-908ed101. Use the paired releases with a scoped wrapper and stock consumers, compare cold and warm services with serialized, one-shot, same algorithm CPU and LLVM. Validate physical nonce bindings and archive contents on fresh, BIAS and path-copy API edits.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
E-0e1ac76a, H-908ed101 falsified. Two GX10 screens each with warmup and three shuffled measured rounds. Pristine downstream executable, stale and missing delivery rejected, BIAS and API edit, E0061 repair and no-op verified. Same CPU and GPU replies and binaries. Live 1.31x and 1.12x, cold shared 0.71x and 0.56x. Zero overlap between dependencies. CPU service time lower in both screens. Amplified runtime slower, 8.566 vs 1.922 ms on core 6. No full-suite or hardware gain claimed.
<!-- SECTION:FINAL_SUMMARY:END -->
