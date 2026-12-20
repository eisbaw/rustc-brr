---
id: TASK-014
title: Sweep independent exports beyond the 16-definition compiler limit
status: Done
assignee:
  - '@scale'
created_date: '2026-12-20T19:20:00Z'
updated_date: '2026-12-20T19:39:00Z'
labels:
  - research
  - scaling
dependencies:
  - TASK-009
priority: medium
ordinal: 14000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Hyp P-1fe8903a needs 1,16,256,4096 independent exports with identical scalar body and generic helper. TASK-009 was limited to a three-definition pilot and one 16-definition tree, one export each. Scale the compiler capacity and symbol handling before interpreting an export-count sweep.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Support bounded variable-size MIR and ELF with sufficient export capacity; validate actual symbols, native results and byte parity.
- [x] #2 Compare pack-through-object against the best CPU option for every point including cold/warm startup, and record the measurement or failure per point in Hyp.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Extend the driver and shared compiler to independent named exports. Scale device work per definition and compact ELF emission. Validate symbol coverage and native parity, then perform paired cold and warm sweeps against LLVM and flat CPU with evidence in Hyp.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
GPU2 fork 14ce6683c. GX10 incremental dev and matched release compiler builds exit 0. Fresh upstream + bundle setup via temporary parent index resolves clean 14ce6683c. Fresh and persistent GPU pilot oracle pass 2×68 input cases, 4 call edges, 4 explicit rejections. just coverage stress counted four spills, one fold, three eliminated instructions and four generic instances. just batch-test exit 0 with cancellation, stale revision, interleaving and fresh checks. Benchmark smoke overlaps batch-test, exclude it from performance evidence.

Measured independently via just scale on GX10, runs/scale-a6c6eyw4, exit 0. All 420 objects link, all six inputs per symbol pass, and editing one export produces only the three expected failing cases. CPU and CUDA reject the oversized ELF before writing. Warm 4096-export linked latency 413.05 ms vs LLVM 520.44 ms, CPU8 413.58 ms. No demonstrated GPU advantage over flat CPU. See Hyp E-b0365188 and TASK-016 for follow-up. O0 only, driver preparation excluded.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
GPU2 fork 14ce6683c, bounded shared CPU and GPU compiler, 1..4096 export sweep, native checks and timing evidence in E-b0365188. The 1.256x paired linked ratio at 4096 vs LLVM is shared with the CPU implementation.
<!-- SECTION:FINAL_SUMMARY:END -->
