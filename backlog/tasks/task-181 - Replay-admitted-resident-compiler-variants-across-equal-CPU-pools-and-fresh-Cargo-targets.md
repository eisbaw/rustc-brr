---
id: TASK-181
title: >-
  Replay admitted resident compiler variants across equal CPU pools and fresh
  Cargo targets
status: Done
assignee:
  - codex
created_date: '2026-12-22T14:00:00Z'
updated_date: '2026-12-22T15:49:00Z'
labels:
  - research
  - wave20
  - cargo
  - journey
dependencies:
  - TASK-175
references:
  - TASK-176
  - TASK-177
  - TASK-178
  - TASK-179
  - TASK-180
priority: high
ordinal: 184000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/graph-bulk. Require recorded experimental outcomes from TASK-176 through TASK-180 before replay, including first rejected inputs. Use b9b4747 as an independently selectable control. Keep the five-package denominator. Compare strongest correct integrated pipeline, individual contributions and stock without selecting on measured round results.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Use clean GX10 checkout, Nix and just. Pin tools and live worker identities, compare ordinary and matched discovery, effective CPU placement, load and memory pressure at one and eight targets. Include cold setup, warm latency, changed inputs, actual per-unit queue and kernel timelines, transfers and mapped access. Reproduce isolated failure and interruption controls with actual Cargo.
- [x] #2 Publish all unsupported workloads. Test runtime and quality separately. Apply original PRD thresholds to any proposed win. Distinguish host savings, batch makespan and attributable CUDA improvement. Keep integrated replay runnable after rejection of any experimental arm.
- [x] #3 Block scoring until five distinct recorded Hyp outcomes for TASK-176 through TASK-180 are verified, accepting documented rejections. Freeze variant choice, CPU equivalents and pressure policy before timing. Compute the critical-path ceiling by rescheduling with eligible work removed.
- [x] #4 Independently replay indexed b9b4747 without experimental sources or builds using a dedicated selector and isolated revision caches and output roots. Verify live identities, effective CPU sets and residency with the versioned placement probe. Retain raw launch and thread correlations, request mappings, timestamps and randomized order.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Freeze the five Hyp outcomes and use clean GX10 checkouts for a graph-bulk screen. Compare ordinary and cached discovery, stock, matched fused CPU, per-slot and warp CUDA workers at widths one and eight. Recompute target paths from Cargo receipts, keep one resident worker, trace actual overlap, exercise interruption and edits, then run an independently selected b9b4747 indexed control. Leave unsupported packages in the denominator.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Forward-carried from TASK-176. H-a88db7e6 rejected under both single and all-worker residency. Retain gpu-slots for throughput comparison. Warm eight fastest CUDA 194.997 vs matched CPU 189.071 ms in E-9437158d. E-772a9db7 retained all workers and measured 199.749 vs 187.279. Three pairs per screen only. Code quality fails with more than 3x runtime. Preserve separate waits for same-grid isolation and timing. Versioned CPU mask audit in candidates/lexer-cohort/placement.py handles Nix wrapped Cargo.

TASK-177 H-2e4f6f9f E-8f960813 supported on four pairs. Include gpu-dataflow in candidate selection alongside gpu-slots, with a matching CPU release bb62a74db. Warm one/eight CUDA 143.937/194.466 vs CPU 139.327/187.870 ms. Single and eight service unions only 6.92% and 19.03% of CUDA path wall. Measure provider and Cargo time separately. Record 3.26x runtime cost versus stock. Preserve 56b056924 release in GX10 runs/pinned-56b0569.

TASK-178 H-0c87868c rejected in E-cb605b18, coverage 11/74 in a private scalar object. Keep lexer-front outside Cargo scoring, retain its rejection evidence and use the projected path for complete comparison. The raw path's host-built adapter is not equivalent to original Rust metadata.

TASK-180 H-5c7d5908 E-05c21fc9 supports a narrower surplus reduction. The isolated specialization path still fails quality at 4.087 to 4.235 times stock on its separate repeated caller, retains 31 excess keys and 14 attribute discrepancies. Exclude it from Cargo scoring. Keep the integrated session and gpu-dataflow controls and check the scheduling ceiling using target dependency paths, not the sum of overlapping kernel or worker times.

H-40b1299d falsified in E-4c7817c5. Clean GX10 c7b844e03c just graph-bulk. 1,800 unique physical requests over 720 target builds including excluded groups. Raw traces matched all 1,008 instrumented launches. Four warm pairs per width and policy, eight equal CPUs. Independent indexed baseline b9b4747 in E-bb8e99ca, separate cache restoration and rejected identities E-1227d078. Historical baseline only descriptive. Actual interruption, crossed receipts, stale metadata and source, edits, stock import, panic and peer recovery completed. Unsupported tiny, args-cli, generic, derive-json. No five-package or quality pass.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Warm one stock/CPU/GPU 321.898/135.434/142.092 ms, eight 525.758/182.458/195.199 ms. Four concurrent lexer kernels at peak. CUDA lost all 16 matched warm pairs across ordinary and cached discovery. Modeled instant GPU service leaves 131.971 and 184.182 ms. Program runs 3.19 to 3.32 times as long as stock. Carry host projection, compilation and code quality forward.
<!-- SECTION:FINAL_SUMMARY:END -->
