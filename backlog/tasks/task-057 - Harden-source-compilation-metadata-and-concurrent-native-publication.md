---
id: TASK-057
title: Harden source compilation, metadata and concurrent native publication
status: To Do
assignee: []
created_date: '2026-12-21T10:41:00Z'
labels:
  - wave4
  - whole-crate
  - hardening
  - compiler
dependencies:
  - TASK-056
priority: high
ordinal: 58000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Audit the stabilized compiler and gates with all deferred findings. Preserve experimental status of internal formats. Include nonblocking FIFO handling before reads, literal and let/control-flow overflow parity, two-phase reborrows, long backedge liveness, ABI and caller cleanup, malformed ELF section/symbol/relocation indices and host metadata decoding.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Run seeded differential tests, invalid clients, stale typed interfaces, overlapping copies, capacity boundaries including exact fit, relocation-only exhaustion and six wide arguments next to healthy slots. Check failure, cancellation, cold restart, sanitizer logs and no stale publication. Distinguish rejected input from a fatal CUDA context error.
- [ ] #2 Replay documented commands after restoring a clean bundle. Correct confirmed defects, retain minimized reproducers, rerun affected measurements, and record precise residual limits and testing scope in Hyp.
<!-- AC:END -->
