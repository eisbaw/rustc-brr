---
id: TASK-129
title: Compile independent native Cargo consumers concurrently on GX10
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T07:22:00Z'
updated_date: '2026-12-22T07:29:00Z'
labels:
  - research
  - wave12
  - native
  - concurrency
dependencies:
  - TASK-124
  - TASK-126
priority: high
ordinal: 132000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
User priority. Use candidates/compiler-parallel. Run multiple independent binaries with the pinned lexer already published. Compare serial and concurrent GPU and equivalent CPU backends. Separate resident device bandwidth and end-to-end consumer latency. Distinguish independent compilations from one dependency chain. Keep original parity gates.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Produce and execute eight different binaries. Measure widths 1, 2, 4 and 8 with nonce-bound receipts and byte identity across devices. Verify actual simultaneous kernels across requests and negative serialized control in a single CUDA context.
- [x] #2 Charge preparation, launches, linking and startup explicitly. Report paired ready-input and source-to-executable performance against indexed CPU and pristine. This is not frozen suite confirmation.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
H-b1d6e6cb falsified by GX10 E-df48f795 and E-8a52fe47. Independent executable variants after dependency publication. Eight private streams in one context. 384 kernels per trace. Serialized peak 1, ready peak 7 for 16.384 us and source peak 4 for 12 us. Overlap during 70.0% and 7.8% of active kernel time. 40 executable hashes checked with 1152 CUPTI intervals. Live GPU width-eight ready 0.726 ms vs serial GPU 2.765 ms and CPU 0.495. Full consumer batch 122.244 vs 125.278/126.275/131.004 serial/CPU/pristine. Paired 0.992/0.981/1.072x. Separately observed readiness 212.798/217.395/2.126 ms. Adding to warm medians gives projected first batch 335.042/342.673/128.401 ms. This arithmetic excludes first-use penalties. Prebuilt inputs, no Cargo scheduling or upstream compilation timed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Concurrency demonstrated. No stable wall time advantage over parallel CPU. The ready workload exposes far more overlap than source launches.
<!-- SECTION:FINAL_SUMMARY:END -->
