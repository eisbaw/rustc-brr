---
id: TASK-147
title: Measure sustained GPU Rust compilation across larger Cargo graphs
status: Done
assignee:
  - '@codex'
created_date: '2026-12-22T09:27:00Z'
updated_date: '2026-12-22T09:49:00Z'
labels:
  - research
  - wave16
  - throughput
  - parallel
  - cargo
dependencies:
  - TASK-143
  - TASK-145
priority: high
ordinal: 150000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Use candidates/source-throughput. Pre-register target counts and unique seeds. Keep eight Cargo jobs. Reproduce the eight-bin control and increase queue depth to 32 and 64 generated crates. Scale packed native CUDA alongside CPU4, CPU8, serialized GPU and stock. Keep total work identical across modes. Find the cold crossover and the amount attributable to GPU placement.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Verify all selected outputs and fresh Cargo events, source identity, runtime-dependent work, emitted native ELF, metadata-free scope and worker binaries. Compare behavior and runtime to stock, verify CPU and GPU ELF equality. Include a crossed slot or stale source failure.
- [x] #2 Measure at least three randomized groups after warmup under cold and persistent service. Trace concurrency independently. Report queue, host work, time to first and last executable, bodies per second, memory, output quality and paired ratios including 10x. Label generated results separately.
- [x] #3 Use just source-throughput in the Nix shell. Bind allowed target names in workload.py and wrapper.cpp to the registered graph. Refuse an unregistered target. Timestamp artifact arrivals live for all modes. Hold layout and slots fixed between serialized and packed GPU. A missing crossover is a valid result. Report first required launch through Cargo exit including idle time.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pre-registered H-6dc6b20d and H-19d40f19 before new throughput trials. Freeze 8, 32, 64 model binaries with seeds 520023+i, four packed device slots for serialized and live, matched native CPU4/8 and stock -j8. Measure through actual Cargo exit and separate tracing.

GX10 535b31c E-eafc252e and E-d211a522. Repeated 8/32/64 generated release bins with eight Cargo jobs. All 4368 fresh executable outputs had five runtime checks. 1,023 model functions per binary plus Rust entry. CPU and CUDA product hashes agreed. Separate device traces peak four distinct requests vs one serial at each size. Simultaneous fraction of kernel union 57.4/48.1/47.5 percent. Offline queue measurements from the identical raw attempt logs and negative tests of crossed nonces on different slots and unregistered targets supplemented the timed launcher. No observed reader lag. At 64 first/last persistent arrivals 22.714/72.051 ms from Cargo start, peak waiting 1/3/2. Packed cold peak 8 waiting in all trials. Context 192 ms, service ready 228 ms, reserved device space 768 MiB. Includes worker launch through exit in every cold pair. Runtime is launch-inclusive, not the suite gate.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
At 64 persistent GPU 76.366 ms, 858k source bodies/s vs CPU4/8 103.833/103.457 and serial GPU 118.544. Three wins in three, paired medians 1.276/1.355/1.549 respectively. Cold GPU 311.366 ms vs 130.401/203.210 CPU4/8, no cold crossover. Pre-registered cold 10x over stock first observed at 32, paired 19.586x, rising to 35.858x at 64. Compiler substitution, target discovery and emitted code account for much of the difference from stock. CPU uses scalar indexing and a larger arena. Only the two GPU modes share all settings except scheduling. No general Rust claim. Both hypotheses supported at 64.
<!-- SECTION:FINAL_SUMMARY:END -->
