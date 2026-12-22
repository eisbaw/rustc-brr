---
id: TASK-173
title: >-
  Replay the fastest admitted native compiler on clean, edited and concurrent
  Cargo builds
status: Done
assignee: []
created_date: '2026-12-22T12:32:00Z'
updated_date: '2026-12-22T13:58:00Z'
labels:
  - research
  - wave19
  - cargo
  - journey
dependencies:
  - TASK-169
  - TASK-170
  - TASK-172
references:
  - TASK-171
  - hyp/evidence/E-78e7a5e1-bf0c-42e3-9ace-fe45baad3e15.md
priority: high
ordinal: 176000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-replay. Repeat graph-journey in a clean checkout across the new native variants. Retain failed or partial experiments as separately labelled diagnostics and run the previous admitted baseline if the new front end rejects an input.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Use the frozen five-package denominator. Compare fresh CPU and CUDA builds at 1 and 8 targets. Retain ordinary and matched discovery, cold and steady, phase gaps and runtime costs. Preserve unsupported packages and the 2x and 10x criteria. No wall attribution from batch throughput.
- [x] #2 Recheck original source edits, physical device membership, negative inputs, loader, cleanup and stock callers. Record all tool identities and actual launches.
- [x] #3 Upstream dependencies require recorded experimental outcomes. Keep unsuccessful implementation criteria open. Freeze eligible variants before replay and run the independent candidates even if the raw lexer fails. Provide nix-shell --run "just graph-replay" in a clean clone with actual variant selection at both widths.
- [x] #4 Pin per-variant flags and source digests including Rust driver files, executable hashes and worker PID. Reject swapped variants even with a shared native hash. Account for all changed kernel sequences and explicitly identify removed host stages.
- [x] #5 Require fresh source and artifact digests for every target. Replay crossed-receipt and failure-isolation controls on concurrent clients. Keep the prior baseline independently runnable on candidate rejection.
- [x] #6 Bind each CPU and CUDA indexed-table marker to a unique request nonce during concurrent runs. Reject duplicated or missing markers even when the aggregate count equals the width. Retain the independent per-request trace check.
- [x] #7 Harden the native wrapper at publication. Interrupt between artifact renames, verify that an incomplete publication cannot be consumed, and exercise recovery in the same target directory with a previous successful build. Distinguish cancellation before publication from interruption during publication.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-5449770d F-8e3d89dc. Freeze primary indexed tables plus preloaded native driver. Separate arm adds TASK-172 call expansion, and previous unindexed Python dispatch is the independent baseline. Compare matched CPU for each arm, ordinary and cached discovery, stock, cold and steady, widths one and eight, with three measured steady rounds. Raw TASK-171 typing rejected all 74 bodies (E-78e7a5e1), keep that experiment open and exclude it from timed builds. Prior outcomes E-2751e319, E-8e546bd1, E-69883600.

E-23cbae3c first independent clean GX10 clone 04cba98. Pilot exposed a valid one-job order with scalar after lexer. Enforce actual dependencies and exact command arguments. Corrected the per-target through-Cargo-exit stamp and physical nonce and upload checks before clean measurement. Warm ordinary indexed CPU / CUDA 190.477 / 215.106 ms single, 276.473 / 312.714 ms eight. Single cold 524.082 ms CUDA vs 365.788 stock. Eight cold had only one group, so repeat both widths on b9b4747 after separate warmups with explicit transfer reconciliation and load snapshots.

E-5405a85e and E-23cbae3c meet F-8e3d89dc. Reproduce in a clean clone with nix-shell --run 'just graph-replay'. Prior-only fallback via just graph-replay --baseline-only. Primary indexed driver and separate call expansion variant validated on CPU and CUDA. Distinct flags, digests and live PIDs, negative swaps and missing/duplicate markers, per-nonce correlated traces, four original edit paths, stock imports, invalid inputs, dropped and crossed requests, sibling progress, interruption before publication and between renames with same-target repair. Generation checks assume a serialized Cargo writer, no power loss guarantee. Clean b9b4747 has three measured cold and steady groups after warmup. Scores are exploratory.

The dependency audit flagged a conflict between a hard completion edge to TASK-171 and AC3, which explicitly requires replay after rejection. Represent TASK-171 as an experiment reference. Its required outcome is E-78e7a5e1, verified before the replay. The port itself remains open for typing and publication. Keep the completion gate for all three variants used in this measurement.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
At one target warm stock / matched CPU / CUDA 379.150 / 196.181 / 191.589 ms, cold 375.030 / 224.816 / 509.212. At eight warm makespan 761.437 / 269.624 / 309.390, cold 782.956 / 305.232 / 690.484. CUDA 0.890x paired matched CPU at eight. Single changed direction across runs. Lexer work 67.483 ms of 84.332 ms active with zero lexer overlap. Just compiler of five packages. Host still supplies projection, metadata and program MIR. Call expansion program time 2.723x stock at one warm. No promotion.
<!-- SECTION:FINAL_SUMMARY:END -->
