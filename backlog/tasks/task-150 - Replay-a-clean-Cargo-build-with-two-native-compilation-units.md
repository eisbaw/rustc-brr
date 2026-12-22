---
id: TASK-150
title: Replay a clean Cargo build with two native compilation units
status: In Progress
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T09:41:00Z'
labels:
  - research
  - wave16
  - journey
  - cargo
  - performance
dependencies:
  - TASK-148
priority: high
ordinal: 153000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/original-journey to compare stock, disabled fork, stock client with original GPU lexer, and two native units under matched CPU and GPU. Use a fresh clone and one Nix Just command. Test TASK-149 changes only if admitted, retaining the original control. Preserve the existing five-package gate.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify Cargo no-op and both edits including fresh edited comparisons, API break and recovery, panic and drop, consumer probes and dependency tracking. Require explicit proof of which CPU and GPU phases ran, and count worker requests.
- [ ] #2 Charge launch to final executable, include linking, time cold and persistent builds, compare runtime, peak memory and size. Record 2x and 10x gaps and separate placement from algorithm changes. If blocked by an unsupported client keep open and supply evidence to the wave audit.
- [ ] #3 Use just original-journey from the Nix shell with verified restored bundle, sysroots and current combined workers. Sample three randomized groups after warmup. Charge the first required launch through exit, idle included. Record preparation and shutdown separately. Require exact --extern, worker identities, per-CGU and unwind proof. Prime each edit scenario independently. Compare host prep and link against the 40.6 ms reference budget and the new paired targets.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-79362613. Use clean restored stage1, continuous service start through exit and fresh target. Compare two native units with stock, disabled and native lexer alone. Independent primes and clean edited references. Keep additional stock probes and Linux process-tree memory off the timing path.
<!-- SECTION:NOTES:END -->
