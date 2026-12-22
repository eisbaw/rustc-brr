---
id: TASK-173
title: >-
  Replay the fastest admitted native compiler on clean, edited and concurrent
  Cargo builds
status: In Progress
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T13:35:00Z'
labels:
  - research
  - wave19
  - cargo
  - journey
dependencies:
  - TASK-169
  - TASK-170
  - TASK-171
  - TASK-172
priority: high
ordinal: 176000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-replay. Repeat graph-journey in a clean checkout across the new native variants. Retain failed or partial experiments as separately labelled diagnostics and run the previous admitted baseline if the new front end rejects an input.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Use the frozen five-package denominator. Compare fresh CPU and CUDA builds at 1 and 8 targets. Retain ordinary and matched discovery, cold and steady, phase gaps and runtime costs. Preserve unsupported packages and the 2x and 10x criteria. No wall attribution from batch throughput.
- [ ] #2 Recheck original source edits, physical device membership, negative inputs, loader, cleanup and stock callers. Record all tool identities and actual launches.
- [ ] #3 Upstream dependencies require recorded experimental outcomes. Keep unsuccessful implementation criteria open. Freeze eligible variants before replay and run the independent candidates even if the raw lexer fails. Provide nix-shell --run "just graph-replay" in a clean clone with actual variant selection at both widths.
- [ ] #4 Pin per-variant flags and source digests including Rust driver files, executable hashes and worker PID. Reject swapped variants even with a shared native hash. Account for all changed kernel sequences and explicitly identify removed host stages.
- [ ] #5 Require fresh source and artifact digests for every target. Replay crossed-receipt and failure-isolation controls on concurrent clients. Keep the prior baseline independently runnable on candidate rejection.
- [ ] #6 Bind each CPU and CUDA indexed-table marker to a unique request nonce during concurrent runs. Reject duplicated or missing markers even when the aggregate count equals the width. Retain the independent per-request trace check.
- [ ] #7 Harden the native wrapper at publication. Interrupt between artifact renames, verify that an incomplete publication cannot be consumed, and exercise recovery in the same target directory with a previous successful build. Distinguish cancellation before publication from interruption during publication.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-5449770d F-8e3d89dc. Freeze primary indexed tables plus preloaded native driver. Separate arm adds TASK-172 call expansion, and previous unindexed Python dispatch is the independent baseline. Compare matched CPU for each arm, ordinary and cached discovery, stock, cold and steady, widths one and eight, with three measured steady rounds. Raw TASK-171 typing rejected all 74 bodies (E-78e7a5e1), keep that experiment open and exclude it from timed builds. Prior outcomes E-2751e319, E-8e546bd1, E-69883600.
<!-- SECTION:NOTES:END -->
