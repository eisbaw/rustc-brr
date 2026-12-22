---
id: TASK-184
title: >-
  Measure active compiler work and the host critical path across independent GPU
  targets
status: Done
assignee:
  - codex
created_date: '2026-12-22T15:57:00Z'
updated_date: '2026-12-22T19:37:00Z'
labels:
  - research
  - wave21
  - native
  - profiling
  - cuda
dependencies:
  - TASK-183
priority: high
ordinal: 187000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-activity. E-4c7817c5 lost every matched comparison. Reproduce the pinned warm controls from real unmodified source and vary active targets and ready work. Explain why CUDA is slower inside the worker. Keep diagnostics separate from timing.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Trace GX10 one and eight targets plus a separate 32-client load probe with distinct edits. Tie each service slot, kernel, block and instrumented warp to a request. Count active lanes doing useful work, queue depth, idle gaps, serialized dependencies and the longest owner. Give instrumentation overhead against uninstrumented matched CPU and CUDA. Distinguish mapped traffic and DMA. Report hardware counters only if accessible normally, retaining E-b2220c3e or a new diagnostic otherwise. Pin the same eight CPUs for every variant. Use eight Cargo jobs at one target, one per client at eight and 32. Report oversubscription. Define useful lane work per stage over the launched lane capacity and reject missing or swapped witnesses.
- [x] #2 Rebuild the four unit Cargo path including startup, discovery, host projection and publication clocks. Verify output and changed-input parity and rerun the dependency schedule with each large region removed separately. Report separate budgets for a matched CPU win, 2x and 10x. Verify dependency and resource edges before modeling. Mark 32 clients or a fused graph unmodeled unless the new schedule is independently validated.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Use the pinned stock GX10 rustc self-profiler on all five packages. Rank overlapping critical-path costs and bind the largest concrete unit in the compiler package to CUDA traces on the identical Cargo inputs. Require no publication on device failure and repeat with clean workers. Separate CPU discovery, projection, metadata and program MIR from native inference, codegen and link. Keep any unproved unit or workload open.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-22e09049 supported by E-26d59ad0 and E-66c888d8. Pristine stock CPU profiles on GX10 across all five release packages. Lexer LLVM occupancy 86.158/180 ms. Four units lost all 17 LLVM object events. Required resident CUDA lexer product matches through all 21 relocated calls into the final executable. Injected missing and late inputs blocked Cargo. Traced kernels covered 4.73% / 16.19% of instrumented one / eight target wall. Peak 4 overlapping lexer kernels. Uninstrumented warm CUDA medians 139.54 and 186.12 ms lose to matched CPU at 134.14 and 182.97 ms. Earlier high-pressure groups excluded in E-bcfe9d71 / E-026f4c4d. AC1 and AC2 remain open for active lane measurements, 32 distinct edits, and validated critical path removals.

e6f56e79. GX10 Nix just graph-activity plus graph-activity-replay. E-2d322b68 and E-3847af1a confirm required CUDA lexer backend and final link on matched sources. E-5b8387eb and E-2ecfb387 support H-723174f4. At 1, 8 and 32 targets verified 56, 448 and 1792 launch identities per trace. 32 independent BIAS edits on 8 CPUs, four slots, peak 28 waiting. Useful inference/adjustment/local votes 19.30%, 16.98%, 43.92%. Inference owner 59 longest. 69.0% aggregate ordered inference block time at 32. Two 32-client traces have CPU vs device timestamp inversions. Exclude from timing, retain only device chronology, nonce and correlation, independent CPU queues and diagnostic overhead. Hardware counters unavailable E-b2220c3e. E-0e3d94c8 falsifies H-8c17c08e. Used four comparisons in reversal pairs per TESTING.md after excluding warmup. GPU lost 16/16 matched CPU comparisons including startup. Deleting startup alone still misses 2× cold and instant service cannot reach 10× warm. Each cut replays validated dependency and slot edges. 32 clients and fused graphs unmodeled. Budgets, individual differences, pressure and serialized costs in offline replay. 16 mutation checks and Nix just e2e passed. Coverage remains incomplete on the larger semantic workloads.
<!-- SECTION:NOTES:END -->
