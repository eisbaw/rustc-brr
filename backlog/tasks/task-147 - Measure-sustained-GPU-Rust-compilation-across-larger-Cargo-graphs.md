---
id: TASK-147
title: Measure sustained GPU Rust compilation across larger Cargo graphs
status: To Do
assignee: []
created_date: '2026-12-22T09:27:00Z'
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
Use candidates/source-throughput. Pre-register target counts and unique seeds. Keep eight Cargo jobs. Reproduce the eight-bin control and increase width to 32 and 64 generated crates. Scale packed native CUDA alongside CPU4, CPU8, serialized GPU and stock. Keep total work identical across modes. Find the cold crossover and the amount attributable to GPU placement.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Verify all selected outputs and fresh Cargo events, source identity, runtime-dependent work, emitted native ELF, metadata-free scope and worker binaries. Compare behavior and runtime to stock, verify CPU and GPU ELF equality. Include a crossed slot or stale source failure.
- [ ] #2 Measure at least three randomized groups after warmup under cold and persistent service. Trace concurrency independently. Report queue, host work, time to first and last executable, bodies per second, memory, output quality and paired ratios including 10x. Label generated results separately.
<!-- AC:END -->
