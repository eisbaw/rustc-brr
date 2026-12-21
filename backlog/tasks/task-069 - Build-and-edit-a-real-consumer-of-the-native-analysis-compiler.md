---
id: TASK-069
title: Build and edit a real consumer of the native analysis compiler
status: To Do
assignee: []
created_date: '2026-12-21T20:54:00Z'
updated_date: '2026-12-21T23:11:00Z'
labels:
  - wave5
  - research
  - journey
  - cargo
dependencies:
  - TASK-067
  - TASK-068
priority: high
ordinal: 72000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/analysis-journey. Follow the documented Nix and Just setup in a clean checkout. Exercise both entry points on a normal Cargo library and downstream binary using the pinned lexer pair. Keep the unsupported paths visible.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Build from fresh targets, run the stock client and frozen executable, make one API edit and rebuild. Verify ownership, changed outputs, fresh no-op and compiler identity.
- [ ] #2 Trace one broken delivery with a swapped response or hidden CPU query. Require rejection and recovery. Report both policies and select the next one by matched correctness, time including packing and code quality. Record infeasibility if neither qualifies.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
If neither approach improves elapsed time, keep correct designs available for explicitly labeled coverage research. A timing miss prevents promotion as a performance winner. A correctness miss must be repaired first.

For the edit use a disposable path copy of rustc_lexer with the pinned initial bytes. Edit its public API and adjust its caller. Check dirty physical receipts and a fresh no-op. The default public bench_input edit misses this selected library. Keep this proof outside the frozen comparison. If both designs fail correctness, stop expansion and revisit the architecture before the conditional coverage work.

Resolved candidate E-87080ff9 currently refuses the real lexer after partial analysis. Exercise this refusal against the real stock consumer, public edit and recovery. No valid rlib yet. Do not treat successful reduction objects as a full library.
<!-- SECTION:NOTES:END -->
