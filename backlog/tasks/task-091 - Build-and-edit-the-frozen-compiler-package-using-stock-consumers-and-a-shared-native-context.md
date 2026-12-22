---
id: TASK-091
title: >-
  Build and edit the frozen compiler package using stock consumers and a shared
  native context
status: To Do
assignee: []
created_date: '2026-12-22T01:05:00Z'
updated_date: '2026-12-22T01:06:00Z'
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
- [ ] #1 Time clean unmodified Cargo builds. On a primed graph change bench-input BIAS and verify a valid caller and zero GPU requests. Separately break the selected library signature on a path copy, require the unchanged caller to fail and repaired client to pass. Check no-op, nonces, worker identity, dirty submissions, actual archived bytes and executable. Reject stale or missing delivery.
- [ ] #2 Apply TESTING.md timing protocol for a short screen. Include matching policy LLVM, disabled, pristine and same-algorithm controls where available. Report runtime quality, cold and persistent latency, actual queue widths and how much is due to the hardware.
<!-- AC:END -->
